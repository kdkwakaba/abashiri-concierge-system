from datetime import datetime

import pytest
from abashiri.domain.models import TripRequest
from pydantic import ValidationError


def test_trip_request_rejects_an_end_time_before_the_start() -> None:
    with pytest.raises(ValidationError, match="end_at must be after start_at"):
        TripRequest(
            message="網走を楽しみたい",
            start_at=datetime(2026, 8, 6, 15, 0),
            end_at=datetime(2026, 8, 6, 15, 0),
        )