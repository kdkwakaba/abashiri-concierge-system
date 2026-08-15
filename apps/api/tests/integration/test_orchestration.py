from datetime import datetime

from abashiri.domain.models import ReplanRequest, TravelMode, TripRequest, WalkingLoad
from abashiri.services.trip_service import TripService


def test_rain_replan_only_selects_weather_safety_and_prefers_indoor() -> None:
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 13, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.TRANSIT},
        interests={"view"},
    )

    result = TripService().replan(
        ReplanRequest(request=request, update_message="雨が降ってきました")
    )

    assert [recommendation.agent for recommendation in result.diff.agent_recommendations] == [
        "weather_safety"
    ]
    assert "indoor" in result.request.interests


def test_food_replan_keeps_unrelated_conditions_and_excludes_seafood() -> None:
    request = TripRequest(
        message="食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 13, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.TRANSIT},
        interests={"food"},
    )

    result = TripService().replan(ReplanRequest(request=request, update_message="生ものが苦手です"))

    assert result.request.travel_modes == {TravelMode.TRANSIT}
    assert "seafood" in result.request.avoided_meal_tags
    assert all(item.spot.id != "ryuhyo-kaido" for item in result.itinerary.items)


def test_food_replan_makes_meat_a_required_meal_constraint() -> None:
    request = TripRequest(
        message="食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.TRANSIT},
        interests={"food"},
    )

    result = TripService().replan(
        ReplanRequest(request=request, update_message="ランチを肉料理に変えてください")
    )

    assert result.request.required_meal_tags == {"meat"}
    assert result.request.requested_meal_periods
    if result.itinerary is None:
        assert any(issue.type.value == "meal_preference" for issue in result.review.issues)
    else:
        meals = [item for item in result.itinerary.items if item.kind == "meal"]
        assert meals
        assert all("meat" in item.spot.meal_tags for item in meals)


def test_replan_applies_freeform_budget_and_return_time_conditions() -> None:
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.TRANSIT},
        interests={"view"},
    )

    result = TripService().replan(
        ReplanRequest(
            request=request,
            update_message="予算は8,000円にして、16時半までに戻りたいです",
        )
    )

    assert result.request.budget_yen == 8000
    assert result.request.end_at == datetime(2026, 8, 6, 16, 30)
    assert result.request.travel_modes == {TravelMode.TRANSIT}


def test_replan_adds_an_explicit_dinner_request_to_the_planning_message() -> None:
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
    )

    result = TripService().replan(
        ReplanRequest(request=request, update_message="晩御飯を追加してください")
    )

    assert any(item.kind == "meal" and item.start_at.hour >= 17 for item in result.itinerary.items)


def test_replan_compares_against_the_previously_shown_itinerary() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
        recommendation_seed=1,
    )
    previous_itinerary = service._planner.plan(request)
    replacement = previous_itinerary.alternatives[0]

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="この候補に入れ替えてください",
            replacement_spot_id=replacement.spot.id,
            previous_itinerary=previous_itinerary,
        )
    )

    previous_ids = {item.spot.id for item in previous_itinerary.items}
    current_ids = {item.spot.id for item in result.itinerary.items}
    assert result.diff.added_spot_ids == sorted(current_ids - previous_ids)
    assert result.diff.removed_spot_ids == sorted(previous_ids - current_ids)


def test_replan_keeps_the_existing_seed_for_partial_changes() -> None:
    service = TripService()
    request = TripRequest(
        message="景色と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.TRANSIT},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="海鮮以外の食事に変更して、観光の予定は残してください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert result.request.recommendation_seed == request.recommendation_seed
    assert {
        item.spot.id for item in result.itinerary.items if item.kind == "visit"
    } == {item.spot.id for item in previous_itinerary.items if item.kind == "visit"}


def test_replan_moves_a_past_month_to_the_next_year_and_excludes_seasonal_spots() -> None:
    service = TripService()
    request = TripRequest(
        message="流氷を見たい",
        start_at=datetime(2026, 2, 6, 10, 0),
        end_at=datetime(2026, 2, 6, 18, 0),
        travel_modes={TravelMode.TRANSIT},
        interests={"view"},
    )
    previous_itinerary = service._planner.plan(request)

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="8月に変更してください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert result.request.start_at == datetime(2026, 8, 6, 10, 0)
    assert "aurora-drift-ice-cruise" not in {
        item.spot.id for item in result.itinerary.items if item.kind == "visit"
    }


def test_replan_applies_a_short_walking_prompt_without_replacing_existing_visits() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.TRANSIT},
        interests={"view"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="あまり歩けません。移動を短くしてください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert result.request.walking_load is WalkingLoad.SHORT
    assert {
        item.spot.id for item in result.itinerary.items if item.kind == "visit"
    } == {item.spot.id for item in previous_itinerary.items if item.kind == "visit"}