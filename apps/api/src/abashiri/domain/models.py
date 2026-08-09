from datetime import datetime, time
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_serializer, field_validator


class TravelMode(StrEnum):
    WALK = "walk"
    TRANSIT = "transit"
    TAXI = "taxi"
    CAR = "car"


class TravelerProfile(StrEnum):
    FIRST_VISIT = "first_visit"
    REVISITOR = "revisitor"
    LOCAL = "local"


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
    indoor: bool = False
    meal_tags: set[str] = Field(default_factory=set)
    source: Source


class PartyMember(BaseModel):
    kind: Literal["adult", "child"]
    count: int = Field(gt=0)
    age_range: str | None = None


class TripRequest(BaseModel):
    message: str = Field(min_length=1)
    start_at: datetime
    end_at: datetime
    departure_location: str = "網走駅"
    party: list[PartyMember] = Field(
        default_factory=lambda: [PartyMember(kind="adult", count=1)]
    )
    budget_yen: int = Field(default=5000, ge=0)
    travel_modes: set[TravelMode] = Field(default_factory=lambda: {TravelMode.WALK})
    profile: TravelerProfile = TravelerProfile.FIRST_VISIT
    visited_spot_ids: set[str] = Field(default_factory=set)
    avoided_meal_tags: set[str] = Field(default_factory=set)
    interests: set[str] = Field(default_factory=set)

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
    kind: Literal["visit", "meal"] = "visit"
    selection_reason: str


class Itinerary(BaseModel):
    items: list[ItineraryItem]
    alternatives: list[Spot]
    excluded: list[ExcludedCandidate]
    total_cost_yen: int
    summary: str
    assumptions: list[str]


class ConversationRequest(BaseModel):
    message: str = Field(min_length=1)
    start_at: datetime | None = None
    end_at: datetime | None = None
    budget_yen: int | None = Field(default=None, ge=0)


class ConversationResponse(BaseModel):
    request: TripRequest
    itinerary: Itinerary
    missing_information: list[str]


class AgentRecommendation(BaseModel):
    agent: str
    message: str
    prefer_indoor: bool = False
    avoided_meal_tags: set[str] = Field(default_factory=set)


class ReplanRequest(BaseModel):
    request: TripRequest
    update_message: str = Field(min_length=1)


class ReplanningDiff(BaseModel):
    added_spot_ids: list[str]
    removed_spot_ids: list[str]
    agent_recommendations: list[AgentRecommendation]


class ReplanResponse(BaseModel):
    request: TripRequest
    itinerary: Itinerary
    diff: ReplanningDiff
    missing_information: list[str] = Field(default_factory=list)
