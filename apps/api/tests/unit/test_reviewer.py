from datetime import datetime, time

from abashiri.domain.models import MealPeriod, Source, Spot, TravelMode, TripRequest
from abashiri.orchestration.review_coordinator import ReviewCoordinator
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


def test_reviewer_rejects_a_meal_that_does_not_match_the_requested_dish() -> None:
    restaurant = Spot(
        id="jingisukan-restaurant",
        name="ジンギスカン牧場",
        description="ラム肉を楽しめる食堂です。",
        categories={"food"},
        open_time=time(11, 0),
        close_time=time(21, 0),
        visit_minutes=60,
        price_yen=1200,
        meal_tags={"meat"},
        source=Source(
            name="test", url="https://example.test", retrieved_at=datetime(2026, 8, 1)
        ),
    )
    request = TripRequest(
        message="ラーメンを食べたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        requested_meal_terms={"ラーメン"},
    )
    itinerary = ItineraryPlanner([restaurant]).plan(
        request.model_copy(update={"requested_meal_terms": set()})
    )

    review = ItineraryReviewer().review(itinerary, request)

    assert any(issue.type.value == "meal_preference" for issue in review.issues)


def test_review_coordinator_returns_a_safe_meal_alternative_when_exact_match_is_unavailable(
) -> None:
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
            name="test", url="https://example.test", retrieved_at=datetime(2026, 8, 1)
        ),
    )
    cooked_restaurant = seafood_restaurant.model_copy(
        update={"id": "cooked-restaurant", "name": "食堂", "meal_tags": {"cooked"}}
    )
    request = TripRequest(
        message="ランチは肉料理にしたい。海鮮は避けたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        required_meal_tags={"meat"},
        avoided_meal_tags={"seafood"},
        requested_meal_periods={MealPeriod.LUNCH},
    )

    result = ReviewCoordinator(
        ItineraryPlanner([seafood_restaurant, cooked_restaurant])
    ).plan(request)

    assert result.itinerary is not None
    meals = [item for item in result.itinerary.items if item.kind == "meal"]
    assert [meal.spot.id for meal in meals] == ["cooked-restaurant"]
    assert any(issue.type.value == "meal_preference" for issue in result.review.issues)
    assert "代替案" in result.itinerary.assumptions[-1]