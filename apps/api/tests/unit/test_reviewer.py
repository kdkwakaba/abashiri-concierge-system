from datetime import datetime, time

from abashiri.domain.models import MealPeriod, Source, Spot, TravelMode, TripRequest
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.planning.reviewer import ItineraryReviewer


def test_reviewer_rejects_a_seafood_meal_when_meat_is_required() -> None:
    seafood_restaurant = Spot(
        id="seafood-restaurant",
        name="回転寿司",
        description="海鮮料理店",
        categories={"food"},
        open_time=time(11, 0),
        close_time=time(21, 0),
        visit_minutes=60,
        price_yen=1200,
        latitude=44.0206,
        longitude=144.2546,
        meal_tags={"seafood"},
        source=Source(
            name="test",
            url="https://example.test",
            retrieved_at=datetime(2026, 8, 1),
        ),
    )
    request = TripRequest(
        message="ランチは肉料理にしたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        required_meal_tags={"meat"},
        requested_meal_periods={MealPeriod.LUNCH},
    )

    itinerary = ItineraryPlanner([seafood_restaurant]).plan(request)
    review = ItineraryReviewer().review(itinerary, request)

    assert any(issue.type.value == "meal_preference" for issue in review.issues)