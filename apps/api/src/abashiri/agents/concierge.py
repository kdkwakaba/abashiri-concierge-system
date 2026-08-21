import re

from pydantic import BaseModel, Field, field_validator

from abashiri.agents.framework import AgentFrameworkRunner
from abashiri.agents.instruction_loader import load_instruction
from abashiri.domain.meal_preferences import extract_meal_terms, normalize_meal_terms
from abashiri.domain.models import MealPeriod, TravelerProfile, TravelMode, WalkingLoad


class ExtractedConditions(BaseModel):
    travel_modes: set[TravelMode] = Field(default_factory=lambda: {TravelMode.WALK})
    profile: TravelerProfile = TravelerProfile.FIRST_VISIT
    interests: set[str] = Field(default_factory=set, max_length=20)
    avoided_meal_tags: set[str] = Field(default_factory=set, max_length=20)
    required_meal_tags: set[str] = Field(default_factory=set, max_length=20)
    requested_meal_terms: set[str] = Field(default_factory=set, max_length=20)
    replace_meal_preferences: bool = False
    requested_meal_periods: set[MealPeriod] = Field(default_factory=set)
    start_hour: int | None = Field(default=None, ge=0, le=23)
    start_minute: int | None = Field(default=None, ge=0, le=59)
    end_hour: int | None = Field(default=None, ge=0, le=23)
    end_minute: int | None = Field(default=None, ge=0, le=59)
    travel_month: int | None = Field(default=None, ge=1, le=12)
    travel_days: int | None = Field(default=None, ge=1)
    walking_load: WalkingLoad | None = None
    budget_yen: int | None = Field(default=None, ge=0)
    departure_location: str | None = Field(default=None, max_length=80)
    adults: int = Field(default=1, ge=0)
    children: int = Field(default=0, ge=0)
    adult_age_range: str | None = Field(default=None, max_length=40)
    child_age_range: str | None = Field(default=None, max_length=40)

    @field_validator("requested_meal_terms")
    @classmethod
    def normalize_requested_meal_terms(cls, terms: set[str]) -> set[str]:
        return normalize_meal_terms(terms)


class _FoundryExtractedConditions(BaseModel):
    """Foundry structured-output shape; lists avoid unsupported JSON Schema uniqueItems."""

    travel_modes: list[TravelMode] = Field(default_factory=lambda: [TravelMode.WALK])
    profile: TravelerProfile = TravelerProfile.FIRST_VISIT
    interests: list[str] = Field(default_factory=list, max_length=20)
    avoided_meal_tags: list[str] = Field(default_factory=list, max_length=20)
    required_meal_tags: list[str] = Field(default_factory=list, max_length=20)
    requested_meal_terms: list[str] = Field(default_factory=list, max_length=20)
    replace_meal_preferences: bool = False
    requested_meal_periods: list[MealPeriod] = Field(default_factory=list)
    start_hour: int | None = Field(default=None, ge=0, le=23)
    start_minute: int | None = Field(default=None, ge=0, le=59)
    end_hour: int | None = Field(default=None, ge=0, le=23)
    end_minute: int | None = Field(default=None, ge=0, le=59)
    travel_month: int | None = Field(default=None, ge=1, le=12)
    travel_days: int | None = Field(default=None, ge=1)
    walking_load: WalkingLoad | None = None
    budget_yen: int | None = Field(default=None, ge=0)
    departure_location: str | None = Field(default=None, max_length=80)
    adults: int = Field(default=1, ge=0)
    children: int = Field(default=0, ge=0)
    adult_age_range: str | None = Field(default=None, max_length=40)
    child_age_range: str | None = Field(default=None, max_length=40)


class FoundryConnectionError(RuntimeError):
    """Raised when a configured Foundry model cannot extract conditions."""


class Concierge:
    """Extract trip conditions without exposing model reasoning to callers."""

    def extract(self, message: str) -> ExtractedConditions:
        if AgentFrameworkRunner.is_configured():
            try:
                return self._extract_with_foundry(message)
            except Exception as error:
                raise FoundryConnectionError("Foundry condition extraction failed") from error
        return self._extract_with_rules(message)

    @staticmethod
    def _extract_with_rules(message: str) -> ExtractedConditions:
        modes = {TravelMode.WALK}
        if (
            "車なし" in message
            or "車はない" in message
            or re.search(r"車(?:は|を)?使(?:わない|いません)", message)
        ):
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
        meal_preference_replaced = bool(
            re.search(
                r"(?:食事|ランチ|お昼|昼食|昼ご飯|夕食|夕飯|晩ご飯|夜ご飯|ディナー).{0,16}(?:変更|にして)",
                message,
            )
        )
        avoids_seafood = bool(
            re.search(r"(?:海鮮|生もの).{0,12}(?:避け|苦手|以外|なし)", message)
        )
        wants_seafood = not avoids_seafood and bool(
            re.search(
                r"(?:海鮮|寿司).{0,12}(?:食べ|希望|に変更|にして|が(?:いい|良い))", message
            )
        )
        required_meal_tags = set()
        if any(phrase in message for phrase in ("肉料理", "肉が食べ", "ステーキ", "焼肉")):
            required_meal_tags.add("meat")
        if wants_seafood:
            required_meal_tags.add("seafood")
        requested_meal_terms = extract_meal_terms(message)
        meal_preference_replaced = meal_preference_replaced or bool(
            (required_meal_tags or requested_meal_terms)
            and re.search(r"(?:変更|にして|にしたい|が(?:いい|良い)|食べたい)", message)
        )
        requested_meal_periods = {
            period
            for keyword, period in (
                ("ランチ", MealPeriod.LUNCH),
                ("お昼", MealPeriod.LUNCH),
                ("昼食", MealPeriod.LUNCH),
                ("昼ご飯", MealPeriod.LUNCH),
                ("夕食", MealPeriod.DINNER),
                ("夕飯", MealPeriod.DINNER),
                ("晩ご飯", MealPeriod.DINNER),
                ("夜ご飯", MealPeriod.DINNER),
                ("ディナー", MealPeriod.DINNER),
            )
            if keyword in message
        }
        profile = TravelerProfile.FIRST_VISIT
        if "再訪" in message:
            profile = TravelerProfile.REVISITOR
        elif "住んで" in message or "地元" in message:
            profile = TravelerProfile.LOCAL

        end_time_match = re.search(
            r"(\d{1,2})時(?:(\d{1,2})分|半)?(?:まで|頃|ごろ|に(?:戻|帰|到着)|終了)",
            message,
        ) or re.search(
            r"(?:終了|帰着)(?:時刻)?(?:を|は)?\s*(\d{1,2})時(?:(\d{1,2})分|半)?", message
        )
        start_time_match = re.search(
            r"(\d{1,2})時(?:(\d{1,2})分|半)?(?:から|より|に(?:開始|出発)|開始)",
            message,
        ) or re.search(
            r"(?:開始|出発)(?:時刻)?(?:を|は)?\s*(\d{1,2})時(?:(\d{1,2})分|半)?", message
        )
        month_match = re.search(r"(?<!\d)(1[0-2]|[1-9])月", message)
        stay_match = re.search(r"(\d+)泊(\d+)日|(?<!泊)(\d+)日間", message)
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
            avoided_meal_tags={"seafood"} if avoids_seafood else set(),
            required_meal_tags=required_meal_tags,
            requested_meal_terms=requested_meal_terms,
            replace_meal_preferences=meal_preference_replaced,
            requested_meal_periods=requested_meal_periods,
            start_hour=int(start_time_match.group(1)) if start_time_match else None,
            start_minute=(
                int(start_time_match.group(2))
                if start_time_match and start_time_match.group(2)
                else 30
                if start_time_match and "半" in start_time_match.group(0)
                else None
            ),
            end_hour=int(end_time_match.group(1)) if end_time_match else None,
            end_minute=(
                int(end_time_match.group(2))
                if end_time_match and end_time_match.group(2)
                else 30
                if end_time_match and "半" in end_time_match.group(0)
                else None
            ),
            travel_month=(
                int(month_match.group(1))
                if month_match
                else next(
                    (
                        month
                        for keyword, month in (("冬", 2), ("春", 5), ("夏", 8), ("秋", 10))
                        if keyword in message
                    ),
                    None,
                )
            ),
            travel_days=(int(stay_match.group(2) or stay_match.group(3)) if stay_match else None),
            walking_load=(
                WalkingLoad.SHORT
                if re.search(r"あまり歩(?:け|き)|歩く距離を短|長距離を歩", message)
                else None
            ),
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
        conditions = AgentFrameworkRunner.run_structured(
            name="abashiri_concierge",
            instructions=load_instruction("concierge"),
            message=message,
            response_format=_FoundryExtractedConditions,
        )
        extracted = ExtractedConditions.model_validate(conditions.model_dump())
        if extracted.travel_modes:
            return extracted
        return extracted.model_copy(
            update={"travel_modes": Concierge._extract_with_rules(message).travel_modes}
        )
