import re
import secrets
from datetime import datetime, time
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_serializer, field_validator, model_validator

from abashiri.domain.meal_preferences import normalize_meal_terms


class TravelMode(StrEnum):
    WALK = "walk"
    TRANSIT = "transit"
    TAXI = "taxi"
    CAR = "car"


class TravelerProfile(StrEnum):
    FIRST_VISIT = "first_visit"
    REVISITOR = "revisitor"
    LOCAL = "local"


class TripInterest(StrEnum):
    VIEW = "view"
    CULTURE = "culture"
    FOOD = "food"
    EXPERIENCE = "unique experiences"
    SHOPPING = "shopping"


class WalkingLoad(StrEnum):
    SHORT = "short"
    STANDARD = "standard"
    ANY = "any"


class MealPeriod(StrEnum):
    LUNCH = "lunch"
    DINNER = "dinner"


class ReviewIssueType(StrEnum):
    OPERATING_HOURS = "operating_hours"
    SEASONAL_AVAILABILITY = "seasonal_availability"
    MEAL_PREFERENCE = "meal_preference"
    TIME_WINDOW = "time_window"
    TRANSIT_FEASIBILITY = "transit_feasibility"


class Source(BaseModel):
    name: str
    url: str
    retrieved_at: datetime
    needs_confirmation: bool = False


class Spot(BaseModel):
    id: str
    name: str
    description: str
    categories: set[str]
    open_time: time
    close_time: time
    visit_minutes: int = Field(gt=0)
    price_yen: int = Field(ge=0)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    indoor: bool = False
    meal_tags: set[str] = Field(default_factory=set)
    available_months: set[int] = Field(default_factory=set)
    source: Source


class PartyMember(BaseModel):
    kind: Literal["adult", "child"]
    count: int = Field(gt=0)
    age_range: str | None = None

    @field_validator("age_range")
    @classmethod
    def normalize_age_range(cls, age_range: str | None) -> str | None:
        if age_range is None:
            return None

        normalized = age_range.strip().casefold()
        translations = {
            "elementary school": "小学生",
            "elementary school student": "小学生",
            "preschool": "未就学児",
        }
        if normalized in translations:
            return translations[normalized]

        age_match = re.fullmatch(r"(early|late)\s+(\d{1,2})s", normalized)
        if age_match:
            period, decade = age_match.groups()
            return f"{decade}代{'前半' if period == 'early' else '後半'}"
        decade_match = re.fullmatch(r"(\d{1,2})s", normalized)
        if decade_match:
            return f"{decade_match.group(1)}代"
        return age_range.strip()


class TripRequest(BaseModel):
    message: str = Field(min_length=1)
    start_at: datetime
    end_at: datetime
    departure_location: str = "網走駅"
    return_location: str = "網走駅"
    party: list[PartyMember] = Field(
        default_factory=lambda: [PartyMember(kind="adult", count=1)]
    )
    budget_yen: int | None = Field(default=None, ge=0)
    travel_modes: set[TravelMode] = Field(default_factory=lambda: {TravelMode.WALK})
    profile: TravelerProfile = TravelerProfile.FIRST_VISIT
    visited_spot_ids: set[str] = Field(default_factory=set)
    excluded_spot_ids: set[str] = Field(default_factory=set)
    avoided_meal_tags: set[str] = Field(default_factory=set)
    required_meal_tags: set[str] = Field(default_factory=set)
    requested_meal_terms: set[str] = Field(default_factory=set)
    requested_meal_periods: set[MealPeriod] = Field(default_factory=set)
    interests: set[str] = Field(default_factory=set)
    walking_load: WalkingLoad = WalkingLoad.STANDARD
    prefer_indoor: bool = False
    preferred_spot_id: str | None = None
    recommendation_seed: int = Field(default_factory=lambda: secrets.randbits(63))

    @field_validator("requested_meal_terms")
    @classmethod
    def normalize_requested_meal_terms(cls, terms: set[str]) -> set[str]:
        return normalize_meal_terms(terms)

    @field_validator("end_at")
    @classmethod
    def end_must_follow_start(cls, end_at: datetime, info: object) -> datetime:
        start_at = getattr(info, "data", {}).get("start_at")
        if start_at is not None and end_at <= start_at:
            raise ValueError("end_at must be after start_at")
        return end_at

    @field_serializer("travel_modes")
    def serialize_travel_modes(self, modes: set[TravelMode]) -> list[str]:
        return sorted(mode.value for mode in modes)


class ExcludedCandidate(BaseModel):
    spot_id: str
    spot_name: str
    reason: str


class ItineraryItem(BaseModel):
    spot: Spot
    start_at: datetime
    end_at: datetime
    travel_minutes: int = Field(ge=0)
    travel_minutes_by_mode: dict[TravelMode, int]
    kind: Literal["visit", "meal", "return"] = "visit"
    selection_reason: str


class Itinerary(BaseModel):
    items: list[ItineraryItem]
    alternatives: list[ItineraryItem]
    excluded: list[ExcludedCandidate] = Field(default_factory=list)
    total_cost_yen: int
    summary: str
    assumptions: list[str]


class ReviewIssue(BaseModel):
    type: ReviewIssueType
    message: str
    spot_id: str | None = None


class PlanReview(BaseModel):
    issues: list[ReviewIssue] = Field(default_factory=list)
    attempts: int = Field(default=1, ge=1)
    rechecked_agents: list[str] = Field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.issues


class ConversationRequest(BaseModel):
    message: str = Field(default="", max_length=500)
    start_at: datetime | None = None
    end_at: datetime | None = None
    budget_yen: int | None = Field(default=None, ge=0)
    adult_count: int | None = Field(default=None, ge=0)
    child_count: int | None = Field(default=None, ge=0)
    travel_modes: set[TravelMode] | None = None
    interests: set[TripInterest] | None = None
    walking_load: WalkingLoad | None = None
    prefer_indoor: bool | None = None

    @field_validator("message")
    @classmethod
    def normalize_message(cls, message: str) -> str:
        return message.strip()

    @field_validator("travel_modes")
    @classmethod
    def travel_modes_must_not_be_empty(
        cls, travel_modes: set[TravelMode] | None
    ) -> set[TravelMode] | None:
        if travel_modes is not None and not travel_modes:
            raise ValueError("travel_modes must contain at least one mode")
        return travel_modes

    @model_validator(mode="after")
    def validate_intake(self) -> "ConversationRequest":
        if self.start_at is not None and self.end_at is not None and self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        if self.adult_count is not None or self.child_count is not None:
            if (self.adult_count or 0) + (self.child_count or 0) < 1:
                raise ValueError("at least one traveler is required")
        if not self.message and self.adult_count is None and self.child_count is None:
            raise ValueError("message or traveler counts are required")
        return self


class ConversationResponse(BaseModel):
    request: TripRequest
    itinerary: Itinerary | None = None
    missing_information: list[str]
    review: PlanReview = Field(default_factory=PlanReview)


class AgentRecommendation(BaseModel):
    agent: str
    message: str
    prefer_indoor: bool = False
    avoided_meal_tags: set[str] = Field(default_factory=set)
    required_meal_tags: set[str] = Field(default_factory=set)


class ReplanRequest(BaseModel):
    request: TripRequest
    update_message: str = Field(min_length=1, max_length=500)
    replacement_spot_id: str | None = None
    previous_itinerary: Itinerary | None = None


class ReplanningDiff(BaseModel):
    added_spot_ids: list[str]
    removed_spot_ids: list[str]
    rescheduled_spot_ids: list[str] = Field(default_factory=list)
    agent_recommendations: list[AgentRecommendation]


class ReplanResponse(BaseModel):
    request: TripRequest
    itinerary: Itinerary | None = None
    diff: ReplanningDiff
    missing_information: list[str] = Field(default_factory=list)
    review: PlanReview = Field(default_factory=PlanReview)
