from datetime import datetime

from abashiri.domain.models import (
    MealPeriod,
    PlanReview,
    ReplanRequest,
    TravelMode,
    TripRequest,
    WalkingLoad,
)
from abashiri.orchestration.review_coordinator import ReviewedPlan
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
    if result.missing_information:
        assert "直前の旅程を表示しています" in result.missing_information[0]
    else:
        meals = [item for item in result.itinerary.items if item.kind == "meal"]
        assert meals
        assert all("meat" in item.spot.meal_tags for item in meals)


def test_replan_replaces_previous_meal_preferences_on_a_follow_up_request() -> None:
    service = TripService()
    request = TripRequest(
        message="食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"food"},
    )
    first = service.replan(
        ReplanRequest(request=request, update_message="海鮮は避けてください")
    )

    result = service.replan(
        ReplanRequest(
            request=first.request,
            previous_itinerary=first.itinerary,
            update_message="食事を海鮮に変更してください",
        )
    )

    assert result.request.avoided_meal_tags == set()
    assert result.request.required_meal_tags == {"seafood"}


def test_replan_replaces_the_meal_period_for_a_follow_up_request() -> None:
    service = TripService()
    request = TripRequest(
        message="食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"food"},
    )
    first = service.replan(
        ReplanRequest(request=request, update_message="お昼ご飯を肉料理に変更してください")
    )

    result = service.replan(
        ReplanRequest(
            request=first.request,
            previous_itinerary=first.itinerary,
            update_message="夕飯を肉料理に変更してください",
        )
    )

    assert {period.value for period in first.request.requested_meal_periods} == {"lunch"}
    assert {period.value for period in result.request.requested_meal_periods} == {"dinner"}


def test_replan_meal_change_keeps_the_other_existing_meal_period() -> None:
    service = TripService()
    request = TripRequest(
        message="ランチと夕飯を食べたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        requested_meal_periods={MealPeriod.LUNCH, MealPeriod.DINNER},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="ランチを肉料理に変更してください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert result.request.requested_meal_periods == {
        MealPeriod.LUNCH,
        MealPeriod.DINNER,
    }


def test_replan_keeps_the_same_restaurants_when_a_named_spot_is_changed() -> None:
    service = TripService()
    request = TripRequest(
        message="観光と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)
    previous_meals = [
        item.spot.id for item in previous_itinerary.items if item.kind == "meal"
    ]
    target = next(item for item in previous_itinerary.items if item.kind == "visit")

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message=f"{target.spot.name}を別の場所に変更してください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert previous_meals
    assert [item.spot.id for item in result.itinerary.items if item.kind == "meal"] == (
        previous_meals
    )


def test_replan_reflects_a_negated_meal_preference() -> None:
    service = TripService()
    request = TripRequest(
        message="観光と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="海鮮以外の食事にしてください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert result.request.avoided_meal_tags == {"seafood"}
    assert result.request.required_meal_tags == set()
    assert result.request.requested_meal_terms == set()
    assert result.missing_information == []
    assert [item.spot.id for item in result.itinerary.items] != [
        item.spot.id for item in previous_itinerary.items
    ]


def test_replan_applies_every_change_requested_in_one_message() -> None:
    service = TripService()
    request = TripRequest(
        message="観光と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)
    targets = [item for item in previous_itinerary.items if item.kind == "visit"][:2]
    names = "と".join(item.spot.name for item in targets)

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message=f"{names}を別の場所に変えて、夕食は肉料理にしてください",
            previous_itinerary=previous_itinerary,
        )
    )

    current_visit_ids = {item.spot.id for item in result.itinerary.items if item.kind == "visit"}
    assert all(item.spot.id not in current_visit_ids for item in targets)
    assert {item.spot.id for item in targets} <= result.request.excluded_spot_ids
    assert result.request.required_meal_tags == {"meat"}


def test_replan_swaps_out_a_visit_when_an_alternative_is_selected() -> None:
    service = TripService()
    request = TripRequest(
        message="観光を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)
    previous_visit_ids = [
        item.spot.id for item in previous_itinerary.items if item.kind == "visit"
    ]
    replacement = previous_itinerary.alternatives[0]

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="入れ替え候補を反映してください",
            previous_itinerary=previous_itinerary,
            replacement_spot_id=replacement.spot.id,
        )
    )

    current_visit_ids = [item.spot.id for item in result.itinerary.items if item.kind == "visit"]
    assert replacement.spot.id in current_visit_ids
    assert len(current_visit_ids) == len(previous_visit_ids)
    assert current_visit_ids[:-1] == previous_visit_ids[:-1]


def test_replan_removes_the_named_visit_the_traveller_asked_to_change() -> None:
    service = TripService()
    request = TripRequest(
        message="観光を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)
    target = next(item for item in previous_itinerary.items if item.kind == "visit")
    previous_visit_ids = [
        item.spot.id for item in previous_itinerary.items if item.kind == "visit"
    ]

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message=f"{target.spot.name}を別の場所に変更してください",
            previous_itinerary=previous_itinerary,
        )
    )

    current_visit_ids = [item.spot.id for item in result.itinerary.items if item.kind == "visit"]
    assert target.spot.id not in current_visit_ids
    assert target.spot.id in result.request.excluded_spot_ids
    assert [
        spot_id for spot_id in previous_visit_ids if spot_id != target.spot.id
    ] == [spot_id for spot_id in current_visit_ids if spot_id in previous_visit_ids]


def test_replan_keeps_existing_meals_when_only_sightseeing_is_changed() -> None:
    service = TripService()
    request = TripRequest(
        message="観光と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)
    previous_meals = [
        (item.spot.id, item.start_at) for item in previous_itinerary.items if item.kind == "meal"
    ]

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="観光スポットを変更してください",
            previous_itinerary=previous_itinerary,
        )
    )

    current_meals = [
        (item.spot.id, item.start_at) for item in result.itinerary.items if item.kind == "meal"
    ]
    assert previous_meals
    assert current_meals[: len(previous_meals)] == previous_meals


def test_replan_applies_the_meal_change_even_when_some_conditions_stay_unmet() -> None:
    service = TripService()
    request = TripRequest(
        message="景色と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)
    previous_meal_ids = [
        item.spot.id for item in previous_itinerary.items if item.kind == "meal"
    ]

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="ランチを肉料理に変更してください",
            previous_itinerary=previous_itinerary,
        )
    )

    current_meal_ids = [item.spot.id for item in result.itinerary.items if item.kind == "meal"]
    assert current_meal_ids != previous_meal_ids
    assert result.missing_information == [
        "希望条件の一部を満たせないため、旅程の確認が必要です"
    ]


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


def test_replan_applies_changed_departure_and_return_times() -> None:
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
    )

    result = TripService().replan(
        ReplanRequest(request=request, update_message="出発を11時に変更して、19時に戻りたいです")
    )

    assert result.request.start_at == datetime(2026, 8, 6, 11, 0)
    assert result.request.end_at == datetime(2026, 8, 6, 19, 0)
    assert result.itinerary.items[0].start_at >= result.request.start_at
    assert result.diff.rescheduled_spot_ids


def test_replan_applies_multiple_updates_from_the_previous_result() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
    )
    first = service.replan(
        ReplanRequest(request=request, update_message="出発を11時に変更してください")
    )

    result = service.replan(
        ReplanRequest(
            request=first.request,
            previous_itinerary=first.itinerary,
            update_message="19時に戻りたいです",
        )
    )

    assert result.request.start_at == datetime(2026, 8, 6, 11, 0)
    assert result.request.end_at == datetime(2026, 8, 6, 19, 0)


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


def test_replan_with_a_selected_alternative_keeps_other_existing_visits() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 9, 0),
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

    previous_visit_ids = {
        item.spot.id for item in previous_itinerary.items if item.kind == "visit"
    }
    current_visit_ids = {item.spot.id for item in result.itinerary.items if item.kind == "visit"}
    assert replacement.spot.id in current_visit_ids
    assert previous_visit_ids & current_visit_ids


def test_replan_selected_alternative_replaces_the_target_after_multiple_replans() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 9, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
        recommendation_seed=1,
    )
    first_itinerary = service._planner.plan(request)
    first_replacement = first_itinerary.alternatives[0]
    first = service.replan(
        ReplanRequest(
            request=request,
            update_message="雨が降ってきました",
            previous_itinerary=first_itinerary,
        )
    )
    second_replacement = first.itinerary.alternatives[0]

    result = service.replan(
        ReplanRequest(
            request=first.request,
            update_message="この候補に入れ替えてください",
            replacement_spot_id=second_replacement.spot.id,
            previous_itinerary=first.itinerary,
        )
    )

    current_visit_ids = {
        item.spot.id for item in result.itinerary.items if item.kind == "visit"
    }
    assert second_replacement.spot.id in current_visit_ids
    assert result.diff.added_spot_ids or result.diff.removed_spot_ids
    assert first_replacement.spot.id != second_replacement.spot.id or result.diff.added_spot_ids


def test_replan_meal_preferences_change_across_follow_up_requests() -> None:
    service = TripService()
    request = TripRequest(
        message="景色と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    first = service.replan(ReplanRequest(request=request, update_message="海鮮は避けてください"))
    second = service.replan(
        ReplanRequest(
            request=first.request,
            previous_itinerary=first.itinerary,
            update_message="食事を肉料理に変更してください",
        )
    )

    assert second.request.avoided_meal_tags == set()
    assert second.request.required_meal_tags == {"meat"}
    assert second.request.interests == {"view", "food"}
    if second.review.issues:
        assert second.missing_information
        assert second.missing_information[0] in {
            "希望条件の一部を満たせないため、旅程の確認が必要です",
            "指定条件をすべて満たす旅程は見つからなかったため、直前の旅程を表示しています",
        }


def test_replan_with_a_named_spot_keeps_other_existing_visits() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 9, 0),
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
            update_message=f"{replacement.spot.name}に行きたいです",
            previous_itinerary=previous_itinerary,
        )
    )

    previous_visit_ids = {
        item.spot.id for item in previous_itinerary.items if item.kind == "visit"
    }
    current_visit_ids = {item.spot.id for item in result.itinerary.items if item.kind == "visit"}
    assert replacement.spot.id in current_visit_ids
    assert previous_visit_ids & current_visit_ids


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


def test_replan_without_schedule_instruction_keeps_existing_dates_and_schedule() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="観光の予定はそのままにしてください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert result.request.start_at == request.start_at
    assert result.request.end_at == request.end_at
    assert [
        (item.spot.id, item.kind, item.start_at, item.end_at)
        for item in result.itinerary.items
    ] == [
        (item.spot.id, item.kind, item.start_at, item.end_at)
        for item in previous_itinerary.items
    ]


def test_replan_keeps_existing_visit_order_when_only_meal_condition_changes() -> None:
    service = TripService()
    request = TripRequest(
        message="景色と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)
    previous_visit_order = [
        item.spot.id for item in previous_itinerary.items if item.kind == "visit"
    ]

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="海鮮以外の食事に変更してください",
            previous_itinerary=previous_itinerary,
        )
    )

    current_visit_order = [
        item.spot.id for item in result.itinerary.items if item.kind == "visit"
    ]
    assert current_visit_order == previous_visit_order


def test_replan_applies_meal_change_while_preserving_requested_sightseeing() -> None:
    service = TripService()
    request = TripRequest(
        message="景色と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        interests={"view", "food"},
        recommendation_seed=123,
    )
    previous_itinerary = service._planner.plan(request)
    previous_visit_ids = {
        item.spot.id for item in previous_itinerary.items if item.kind == "visit"
    }

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="ランチを肉料理に変更して、観光の予定は残してください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert result.request.required_meal_tags == {"meat"}
    current_visit_ids = {
        item.spot.id for item in result.itinerary.items if item.kind == "visit"
    }
    assert current_visit_ids == previous_visit_ids
    meals = [item for item in result.itinerary.items if item.kind == "meal"]
    if result.missing_information:
        assert any(
            phrase in result.missing_information[0]
            for phrase in ("確認が必要です", "直前の旅程を表示しています")
        )
    elif meals:
        if not all("meat" in item.spot.meal_tags for item in meals):
            assert any(issue.type.value == "meal_preference" for issue in result.review.issues)


def test_replan_resolves_a_requested_spot_name() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
    )

    result = service.replan(
        ReplanRequest(request=request, update_message="道の駅 流氷街道網走に行きたいです")
    )

    assert result.request.preferred_spot_id == "ryuhyo-kaido"
    assert "ryuhyo-kaido" in {item.spot.id for item in result.itinerary.items}


def test_replan_keeps_the_previous_itinerary_when_updated_conditions_are_infeasible() -> None:
    service = TripService()
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
    )
    previous_itinerary = service._planner.plan(request)
    service._replanner._review_coordinator = _InfeasibleReviewCoordinator()

    result = service.replan(
        ReplanRequest(
            request=request,
            update_message="条件を変更してください",
            previous_itinerary=previous_itinerary,
        )
    )

    assert result.itinerary == previous_itinerary
    assert result.diff.added_spot_ids == []
    assert result.diff.removed_spot_ids == []
    assert result.missing_information == [
        "指定条件をすべて満たす旅程は見つからなかったため、直前の旅程を表示しています"
    ]


class _InfeasibleReviewCoordinator:
    def plan(self, *args: object, **kwargs: object) -> ReviewedPlan:
        return ReviewedPlan(itinerary=None, review=PlanReview())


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