import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from azure.core.exceptions import AzureError
from azure.identity import DefaultAzureCredential, ManagedIdentityCredential
from pydantic import BaseModel, Field

from abashiri.domain.models import TravelerProfile, TravelMode


class ExtractedConditions(BaseModel):
    travel_modes: set[TravelMode] = Field(default_factory=lambda: {TravelMode.WALK})
    profile: TravelerProfile = TravelerProfile.FIRST_VISIT
    interests: set[str] = Field(default_factory=set)
    avoided_meal_tags: set[str] = Field(default_factory=set)
    start_hour: int | None = Field(default=None, ge=0, le=23)
    end_hour: int | None = Field(default=None, ge=0, le=23)
    budget_yen: int | None = Field(default=None, ge=0)
    departure_location: str | None = None
    adults: int = Field(default=1, ge=0)
    children: int = Field(default=0, ge=0)
    adult_age_range: str | None = None
    child_age_range: str | None = None


class FoundryConnectionError(RuntimeError):
    """Raised when a configured Foundry model cannot extract conditions."""


_CONDITIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "travel_modes": {
            "type": "array",
            "items": {"type": "string", "enum": [mode.value for mode in TravelMode]},
        },
        "profile": {"type": "string", "enum": [profile.value for profile in TravelerProfile]},
        "interests": {"type": "array", "items": {"type": "string"}},
        "avoided_meal_tags": {"type": "array", "items": {"type": "string"}},
        "start_hour": {"type": ["integer", "null"], "minimum": 0, "maximum": 23},
        "end_hour": {"type": ["integer", "null"], "minimum": 0, "maximum": 23},
        "budget_yen": {"type": ["integer", "null"], "minimum": 0},
        "departure_location": {"type": ["string", "null"]},
        "adults": {"type": "integer", "minimum": 0},
        "children": {"type": "integer", "minimum": 0},
        "adult_age_range": {"type": ["string", "null"]},
        "child_age_range": {"type": ["string", "null"]},
    },
    "required": [
        "travel_modes",
        "profile",
        "interests",
        "avoided_meal_tags",
        "start_hour",
        "end_hour",
        "budget_yen",
        "departure_location",
        "adults",
        "children",
        "adult_age_range",
        "child_age_range",
    ],
    "additionalProperties": False,
}

_FOUNDRY_SCOPE = "https://ai.azure.com/.default"


class Concierge:
    """Extract trip conditions without exposing model reasoning to callers."""

    def extract(self, message: str) -> ExtractedConditions:
        if os.getenv("AZURE_FOUNDRY_ENDPOINT") and os.getenv("AZURE_FOUNDRY_MODEL_DEPLOYMENT"):
            try:
                return self._extract_with_foundry(message)
            except (
                AzureError,
                HTTPError,
                URLError,
                OSError,
                ValueError,
                KeyError,
                json.JSONDecodeError,
            ) as error:
                raise FoundryConnectionError("Foundry condition extraction failed") from error
        return self._extract_with_rules(message)

    @staticmethod
    def _foundry_access_token() -> str:
        client_id = os.getenv("AZURE_CLIENT_ID")
        credential = (
            ManagedIdentityCredential(client_id=client_id)
            if client_id
            else DefaultAzureCredential()
        )
        return credential.get_token(_FOUNDRY_SCOPE).token

    @staticmethod
    def _extract_with_rules(message: str) -> ExtractedConditions:
        modes = {TravelMode.WALK}
        if "車なし" in message or "車はない" in message:
            modes.add(TravelMode.TRANSIT)
        elif "車" in message:
            modes = {TravelMode.CAR}
        elif "タクシー" in message:
            modes = {TravelMode.TAXI}

        interest_keywords = (
            ("景色", "view"),
            ("流氷", "view"),
            ("食事", "food"),
            ("歴史", "history"),
        )
        interests = {interest for keyword, interest in interest_keywords if keyword in message}
        profile = TravelerProfile.FIRST_VISIT
        if "再訪" in message:
            profile = TravelerProfile.REVISITOR
        elif "住んで" in message or "地元" in message:
            profile = TravelerProfile.LOCAL

        hour_match = re.search(r"(\d{1,2})時(?:まで|頃|ごろ)", message)
        start_hour_match = re.search(r"(\d{1,2})時(?:から|より)", message)
        budget_match = re.search(r"(\d{1,2}(?:,\d{3})*|\d+)円", message)
        departure_match = re.search(r"(?:今、)?([^、。]{2,40}?)(?:から|より)", message)
        adult_match = re.search(r"大人\s*(\d+)人", message)
        child_match = re.search(r"(?:子ども|子供|児童)\s*(\d+)人", message)
        child_age_match = re.search(
            r"(未就学児|小学生|中学生|高校生|\d{1,2}歳(?:代)?)(?:の)?(?:子ども|子供|児童)?\s*(\d+)人",
            message,
        )
        age_group_match = re.search(
            r"(\d{1,2}代(?:前半|後半)?)(?:の[^、。\d]*)?\s*(\d+)?人?", message
        )
        adults = int(adult_match.group(1)) if adult_match else 1
        adult_age_range = None
        if age_group_match and not adult_match:
            adults = int(age_group_match.group(2) or (2 if "夫婦" in message else 1))
            adult_age_range = age_group_match.group(1)
        return ExtractedConditions(
            travel_modes=modes,
            profile=profile,
            interests=interests,
            avoided_meal_tags={"seafood"} if "生もの" in message or "海鮮" in message else set(),
            start_hour=int(start_hour_match.group(1)) if start_hour_match else None,
            end_hour=int(hour_match.group(1)) if hour_match else None,
            budget_yen=int(budget_match.group(1).replace(",", "")) if budget_match else None,
            departure_location=(
                re.sub(r"\s+", "", departure_match.group(1)) if departure_match else None
            ),
            adults=adults,
            children=int((child_match or child_age_match).group(1 if child_match else 2))
            if child_match or child_age_match
            else 0,
            adult_age_range=adult_age_range,
            child_age_range=child_age_match.group(1) if child_age_match else None,
        )

    @staticmethod
    def _extract_with_foundry(message: str) -> ExtractedConditions:
        endpoint = os.environ["AZURE_FOUNDRY_ENDPOINT"].rstrip("/")
        deployment = os.environ["AZURE_FOUNDRY_MODEL_DEPLOYMENT"]
        request = Request(
            endpoint,
            data=json.dumps(
                {
                    "model": deployment,
                    "input": [
                        {
                            "role": "system",
                            "content": [
                                {
                                    "type": "input_text",
                                    "text": (
                                        "Extract the user's travel conditions. Use only the values "
                                        "allowed by the response schema. Use null for unavailable "
                                        "numeric values and empty arrays for unavailable lists. "
                                        "Express hours in local 24-hour time. Extract a named "
                                        "departure location when given; otherwise use null. Count "
                                        "adults and children separately. Express age ranges in "
                                        "Japanese, for example 20代前半 and 小学生; never return "
                                        "English age-range labels."
                                    ),
                                }
                            ],
                        },
                        {
                            "role": "user",
                            "content": [{"type": "input_text", "text": message}],
                        },
                    ],
                    "text": {
                        "format": {
                            "type": "json_schema",
                            "name": "travel_conditions",
                            "schema": _CONDITIONS_SCHEMA,
                            "strict": True,
                        }
                    },
                }
            ).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {Concierge._foundry_access_token()}",
            },
            method="POST",
        )
        with urlopen(request, timeout=10) as response:  # noqa: S310
            body = json.load(response)
        content = body["output"][0]["content"][0]["text"]
        return ExtractedConditions.model_validate_json(content)