from datetime import datetime

import pytest
from abashiri.domain.models import PartyMember, TripRequest
import pytest
from abashiri.domain.models import ConversationRequest, PartyMember, TripRequest
from pydantic import ValidationError


def test_trip_request_rejects_an_end_time_before_the_start() -> None:
    with pytest.raises(ValidationError, match="end_at must be after start_at"):
        TripRequest(
            message="網走を楽しみたい",
            start_at=datetime(2026, 8, 6, 15, 0),
            end_at=datetime(2026, 8, 6, 15, 0),
        )

def test_conversation_request_accepts_structured_input_without_message() -> None:
    request = ConversationRequest(adult_count=1, travel_modes={"walk"})

    assert request.message == ""
    assert request.adult_count == 1

def test_conversation_request_rejects_zero_travelers() -> None:
    with pytest.raises(ValueError, match="at least one traveler"):
        ConversationRequest(adult_count=0, child_count=0)


def test_party_member_normalizes_english_age_ranges_to_japanese() -> None:
    adults = PartyMember(kind="adult", count=4, age_range="early 20s")
    children = PartyMember(kind="child", count=2, age_range="elementary school")

    assert adults.age_range == "20代前半"
    assert children.age_range == "小学生"