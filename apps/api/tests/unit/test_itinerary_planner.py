from datetime import datetime, time, timedelta

from abashiri.domain.models import (
    MealPeriod,
    PartyMember,
    Source,
    Spot,
    TravelMode,
    TripRequest,
    WalkingLoad,
)
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.providers.mock_catalog import list_spots


class _FixedTimetable:
    def __init__(self, travel_minutes: int) -> None:
        self._travel_minutes = travel_minutes

    def travel_minutes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
        departure_at: datetime,
    ) -> int:
        return self._travel_minutes


def test_planner_excludes_visited_and_incompatible_meals() -> None:
    request = TripRequest(
        message="景色と食事を楽しみたい",
        start_at=datetime(2026, 8, 6, 13, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        budget_yen=5000,
        travel_modes={TravelMode.TRANSIT},
        interests={"view", "food"},
        visited_spot_ids={"tentozan-observatory"},
        avoided_meal_tags={"seafood"},
    )

    itinerary = ItineraryPlanner(list_spots()).plan(request)

    assert all(item.spot.id != "tentozan-observatory" for item in itinerary.items)
    assert all(item.spot.id != "ryuhyo-kaido" for item in itinerary.items)
    assert {candidate.spot_id for candidate in itinerary.excluded} >= {
        "tentozan-observatory",
        "ryuhyo-kaido",
    }
    assert all(
        {TravelMode.WALK, TravelMode.CAR, TravelMode.TAXI} <= item.travel_minutes_by_mode.keys()
        for item in itinerary.items
        if item.kind == "visit"
    )


def test_planner_continues_on_the_next_day() -> None:
    spots = list_spots()
    spots.extend(
        [
            spot.model_copy(update={"id": f"next-day-{spot.id}"})
            for spot in spots
            if "food" not in spot.categories
        ]
    )
    request = TripRequest(
        message="2日間で景色を楽しみたい",
        start_at=datetime(2026, 8, 6, 15, 0),
        end_at=datetime(2026, 8, 7, 18, 0),
        travel_modes={TravelMode.CAR},
        interests={"view"},
    )

    itinerary = ItineraryPlanner(spots).plan(request)

    assert {item.start_at.date() for item in itinerary.items} == {
        datetime(2026, 8, 6).date(),
        datetime(2026, 8, 7).date(),
    }


def test_planner_moves_to_next_day_after_three_visits() -> None:
    spot = list_spots()[0]
    spots = [spot.model_copy(update={"id": f"day-limit-{index}"}) for index in range(4)]
    request = TripRequest(
        message="2日間で観光したい",
        start_at=datetime(2026, 8, 6, 9, 0),
        end_at=datetime(2026, 8, 7, 18, 0),
        interests=set(),
    )

    itinerary = ItineraryPlanner(spots).plan(request)

    assert [item.start_at.date() for item in itinerary.items if item.kind == "visit"] == [
        datetime(2026, 8, 6).date(),
        datetime(2026, 8, 6).date(),
        datetime(2026, 8, 6).date(),
        datetime(2026, 8, 7).date(),
    ]


def test_planner_returns_detailed_replacement_candidates() -> None:
    spot = list_spots()[0]
    spots = [spot.model_copy(update={"id": f"alternative-{index}"}) for index in range(4)]
    request = TripRequest(
        message="1日で観光したい",
        start_at=datetime(2026, 8, 6, 9, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        interests=set(),
        recommendation_seed=1,
    )

    itinerary = ItineraryPlanner(spots).plan(request)

    assert len(itinerary.alternatives) == 1
    alternative = itinerary.alternatives[0]
    assert alternative.spot.id in {
        "alternative-0",
        "alternative-1",
        "alternative-2",
        "alternative-3",
    }
    assert alternative.start_at < alternative.end_at
    assert {TravelMode.WALK, TravelMode.CAR, TravelMode.TAXI} <= (
        alternative.travel_minutes_by_mode.keys()
    )
    assert "入れ替えても" in alternative.selection_reason


def test_planner_varies_equally_scored_candidates_by_recommendation_seed() -> None:
    spot = list_spots()[0]
    spots = [spot.model_copy(update={"id": f"candidate-{index}"}) for index in range(4)]
    selected_alternatives = set()

    for seed in range(8):
        request = TripRequest(
            message="1日で観光したい",
            start_at=datetime(2026, 8, 6, 9, 0),
            end_at=datetime(2026, 8, 6, 18, 0),
            interests=set(),
            recommendation_seed=seed,
        )
        itinerary = ItineraryPlanner(spots).plan(request)
        selected_alternatives.add(itinerary.alternatives[0].spot.id)

    assert len(selected_alternatives) > 1


def test_planner_varies_equally_suitable_meal_candidates_by_recommendation_seed() -> None:
    spot = list_spots()[0]
    restaurants = [
        spot.model_copy(
            update={
                "id": f"restaurant-{index}",
                "categories": {"food"},
                "visit_minutes": 60,
                "price_yen": 1200,
            }
        )
        for index in range(2)
    ]
    selected_meals = set()

    for seed in range(8):
        request = TripRequest(
            message="昼食を食べたい",
            start_at=datetime(2026, 8, 6, 10, 0),
            end_at=datetime(2026, 8, 6, 18, 0),
            travel_modes={TravelMode.CAR},
            interests={"food"},
            recommendation_seed=seed,
        )
        itinerary = ItineraryPlanner(restaurants).plan(request)
        selected_meals.add(next(item.spot.id for item in itinerary.items if item.kind == "meal"))

    assert selected_meals == {"restaurant-0", "restaurant-1"}


def test_planner_selects_only_the_requested_dish() -> None:
    base_spot = list_spots()[0]
    ramen_restaurant = base_spot.model_copy(
        update={
            "id": "ramen-restaurant",
            "name": "網走ラーメン店",
            "description": "地元食材を使ったラーメンを提供します。",
            "categories": {"food"},
            "meal_tags": {"ramen"},
            "open_time": time(11, 0),
            "close_time": time(15, 0),
            "visit_minutes": 60,
        }
    )
    jingisukan_restaurant = ramen_restaurant.model_copy(
        update={
            "id": "jingisukan-restaurant",
            "name": "網走ジンギスカン店",
            "description": "ラム肉のジンギスカンを提供します。",
            "meal_tags": {"meat"},
        }
    )
    request = TripRequest(
        message="ランチはラーメンにしたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 14, 0),
        travel_modes={TravelMode.CAR},
        requested_meal_terms={"ラーメン"},
    )

    itinerary = ItineraryPlanner([ramen_restaurant, jingisukan_restaurant]).plan(request)

    meals = [item for item in itinerary.items if item.kind == "meal"]
    assert [meal.spot.id for meal in meals] == ["ramen-restaurant"]


def test_planner_matches_a_dish_name_variant() -> None:
    base_spot = list_spots()[0]
    sushi_restaurant = base_spot.model_copy(
        update={
            "id": "sushi-restaurant",
            "name": "網走鮨店",
            "description": "地元の魚介を使った握りを提供します。",
            "categories": {"food"},
            "meal_tags": {"seafood"},
            "open_time": time(11, 0),
            "close_time": time(15, 0),
            "visit_minutes": 60,
        }
    )
    request = TripRequest(
        message="ランチはお寿司にしたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 14, 0),
        travel_modes={TravelMode.CAR},
        requested_meal_terms={"お寿司"},
    )

    itinerary = ItineraryPlanner([sushi_restaurant]).plan(request)

    assert request.requested_meal_terms == {"寿司"}
    assert [item.spot.id for item in itinerary.items if item.kind == "meal"] == ["sushi-restaurant"]


def test_planner_schedules_an_explicit_dinner_without_an_extra_lunch() -> None:
    restaurant = list_spots()[0].model_copy(
        update={
            "id": "dinner-restaurant",
            "name": "網走食堂",
            "description": "夕食を提供する食堂です。",
            "categories": {"food"},
            "open_time": time(11, 0),
            "close_time": time(21, 0),
            "visit_minutes": 60,
        }
    )
    request = TripRequest(
        message="夕飯を食べたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        requested_meal_periods={MealPeriod.DINNER},
    )

    itinerary = ItineraryPlanner([restaurant]).plan(request)

    meals = [item for item in itinerary.items if item.kind == "meal"]
    assert len(meals) == 1
    assert meals[0].start_at.hour >= 18


def test_planner_schedules_both_requested_meal_periods() -> None:
    restaurant = list_spots()[0].model_copy(
        update={
            "id": "all-day-restaurant",
            "name": "網走食堂",
            "description": "昼食と夕食を提供する食堂です。",
            "categories": {"food"},
            "open_time": time(11, 0),
            "close_time": time(21, 0),
            "visit_minutes": 60,
        }
    )
    request = TripRequest(
        message="ランチと夕飯を食べたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
        requested_meal_periods={MealPeriod.LUNCH, MealPeriod.DINNER},
    )

    itinerary = ItineraryPlanner([restaurant]).plan(request)

    meal_hours = [item.start_at.hour for item in itinerary.items if item.kind == "meal"]
    assert any(hour < 15 for hour in meal_hours)
    assert any(hour >= 18 for hour in meal_hours)


def test_planner_includes_the_selected_replacement_candidate() -> None:
    spot = list_spots()[0]
    spots = [spot.model_copy(update={"id": f"alternative-{index}"}) for index in range(4)]
    request = TripRequest(
        message="1日で観光したい",
        start_at=datetime(2026, 8, 6, 9, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        interests=set(),
        preferred_spot_id="alternative-3",
    )

    itinerary = ItineraryPlanner(spots).plan(request)

    assert "alternative-3" in {item.spot.id for item in itinerary.items}


def test_planner_scores_activities_for_multiple_adults() -> None:
    activity = list_spots()[0].model_copy(update={"categories": {"activity"}})
    request = TripRequest(
        message="大人4人で体験をしたい",
        start_at=datetime(2026, 8, 6, 13, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        interests=set(),
        party=[PartyMember(kind="adult", count=4)],
    )

    assert ItineraryPlanner._score(activity, request) == 2


def test_planner_softly_prefers_indoor_short_stay_options() -> None:
    indoor_spot = list_spots()[0].model_copy(update={"indoor": True, "visit_minutes": 45})
    outdoor_spot = list_spots()[0].model_copy(update={"indoor": False, "visit_minutes": 90})
    request = TripRequest(
        message="短時間で屋内を優先したい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        walking_load=WalkingLoad.SHORT,
        prefer_indoor=True,
    )

    assert ItineraryPlanner._score(indoor_spot, request) > ItineraryPlanner._score(
        outdoor_spot, request
    )
    assert ItineraryPlanner._exclusion_reason(outdoor_spot, request) is None


def test_planner_does_not_apply_a_budget_cap_when_it_is_not_specified() -> None:
    expensive_spot = list_spots()[0].model_copy(update={"price_yen": 10000})
    request = TripRequest(
        message="予算は決めていません",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        budget_yen=None,
    )

    itinerary = ItineraryPlanner([expensive_spot]).plan(request)

    assert [item.spot.id for item in itinerary.items if item.kind == "visit"] == [
        expensive_spot.id
    ]


def test_planner_excludes_spots_outside_their_available_season() -> None:
    drift_ice_cruise = list_spots()[0].model_copy(
        update={"id": "aurora-drift-ice-cruise", "available_months": {1, 2}}
    )
    request = TripRequest(
        message="流氷を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        interests={"view"},
    )

    itinerary = ItineraryPlanner([drift_ice_cruise]).plan(request)

    assert not [item for item in itinerary.items if item.kind == "visit"]
    assert itinerary.excluded[0].reason == "この時期は営業・見頃の対象外です"


def test_planner_includes_spots_during_their_available_season() -> None:
    drift_ice_cruise = list_spots()[0].model_copy(
        update={"id": "aurora-drift-ice-cruise", "available_months": {1, 2}}
    )
    request = TripRequest(
        message="流氷を見たい",
        start_at=datetime(2026, 2, 6, 10, 0),
        end_at=datetime(2026, 2, 6, 20, 0),
        interests={"view"},
    )

    itinerary = ItineraryPlanner([drift_ice_cruise]).plan(request)

    assert [item.spot.id for item in itinerary.items if item.kind == "visit"] == [
        drift_ice_cruise.id
    ]


def test_planner_excludes_drift_ice_in_march() -> None:
    drift_ice_cruise = list_spots()[0].model_copy(
        update={"id": "aurora-drift-ice-cruise", "available_months": {1, 2}}
    )
    request = TripRequest(
        message="流氷を見たい",
        start_at=datetime(2026, 3, 6, 10, 0),
        end_at=datetime(2026, 3, 6, 20, 0),
        interests={"view"},
    )

    itinerary = ItineraryPlanner([drift_ice_cruise]).plan(request)

    assert not [item for item in itinerary.items if item.kind == "visit"]
    assert itinerary.excluded[0].reason == "この時期は営業・見頃の対象外です"


def test_planner_schedules_dinner_and_returns_by_a_late_end_time() -> None:
    visit = list_spots()[0].model_copy(
        update={"id": "evening-view", "open_time": time(9, 0), "close_time": time(20, 0)}
    )
    restaurant = visit.model_copy(
        update={
            "id": "dinner-restaurant",
            "categories": {"food"},
            "open_time": time(17, 0),
            "close_time": time(21, 0),
            "visit_minutes": 60,
        }
    )
    request = TripRequest(
        message="20時まで観光して晩ご飯を食べたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
    )

    itinerary = ItineraryPlanner([visit, restaurant]).plan(request)

    assert any(item.spot.id == restaurant.id and item.kind == "meal" for item in itinerary.items)
    assert itinerary.items[-1].kind == "return"
    assert itinerary.items[-1].end_at <= request.end_at


def test_planner_schedules_dinner_when_an_evening_window_is_available() -> None:
    visit = list_spots()[0].model_copy(
        update={"id": "afternoon-view", "open_time": time(9, 0), "close_time": time(20, 0)}
    )
    restaurant = visit.model_copy(
        update={
            "id": "evening-restaurant",
            "categories": {"food"},
            "open_time": time(17, 0),
            "close_time": time(21, 0),
            "visit_minutes": 60,
        }
    )
    request = TripRequest(
        message="網走を観光したい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.CAR},
    )

    itinerary = ItineraryPlanner([visit, restaurant]).plan(request)

    assert any(
        item.spot.id == restaurant.id
        and item.kind == "meal"
        and time(18, 0) <= item.start_at.time() <= time(20, 0)
        for item in itinerary.items
    )


def test_planner_reserves_at_least_seventy_five_minutes_for_a_visit() -> None:
    spot = list_spots()[0].model_copy(update={"visit_minutes": 30})
    request = TripRequest(
        message="観光したい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
    )

    itinerary = ItineraryPlanner([spot]).plan(request)

    visit = next(item for item in itinerary.items if item.kind == "visit")
    assert visit.end_at - visit.start_at == timedelta(minutes=75)


def test_planner_prioritizes_a_requested_restaurant_only_for_its_meal_period() -> None:
    request = TripRequest(
        message="ランチの店を変更したい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        requested_meal_periods={MealPeriod.LUNCH},
    )
    lunch_target = datetime(2026, 8, 6, 12, 30)
    dinner_target = datetime(2026, 8, 6, 18, 0)

    assert ItineraryPlanner._preferred_spot_for_meal("lunch-restaurant", request, lunch_target)
    assert (
        ItineraryPlanner._preferred_spot_for_meal("lunch-restaurant", request, dinner_target)
        is None
    )


def test_planner_excludes_light_meals_for_dinner() -> None:
    base_spot = list_spots()[0]
    bakery = base_spot.model_copy(
        update={
            "id": "bakery",
            "name": "港のパン屋",
            "description": "軽食とパンを提供するベーカリーです。",
            "categories": {"food"},
            "open_time": time(16, 0),
            "close_time": time(21, 0),
            "visit_minutes": 30,
        }
    )
    restaurant = bakery.model_copy(
        update={
            "id": "restaurant",
            "name": "網走食堂",
            "description": "地元料理を提供する食堂です。",
            "visit_minutes": 60,
        }
    )
    request = TripRequest(
        message="晩ご飯を食べたい",
        start_at=datetime(2026, 8, 6, 16, 30),
        end_at=datetime(2026, 8, 6, 20, 30),
        travel_modes={TravelMode.CAR},
    )

    itinerary = ItineraryPlanner([bakery, restaurant]).plan(request)

    dinner_meals = [
        item for item in itinerary.items if item.kind == "meal" and item.start_at.hour >= 17
    ]
    assert dinner_meals
    assert all(item.spot.id == restaurant.id for item in dinner_meals)


def test_planner_reserves_ninety_minutes_for_an_izakaya_dinner() -> None:
    izakaya = list_spots()[0].model_copy(
        update={
            "id": "izakaya",
            "name": "網走居酒屋",
            "description": "地元料理を楽しめる居酒屋です。",
            "categories": {"food"},
            "meal_tags": {"izakaya"},
            "open_time": time(17, 0),
            "close_time": time(21, 0),
            "visit_minutes": 60,
        }
    )
    request = TripRequest(
        message="晩ご飯を食べたい",
        start_at=datetime(2026, 8, 6, 16, 30),
        end_at=datetime(2026, 8, 6, 20, 30),
        travel_modes={TravelMode.CAR},
    )

    itinerary = ItineraryPlanner([izakaya]).plan(request)

    dinner = next(item for item in itinerary.items if item.kind == "meal")
    assert dinner.end_at - dinner.start_at == timedelta(minutes=90)


def test_planner_totals_all_per_person_fees_and_estimated_meal() -> None:
    spots = [
        list_spots()[0].model_copy(update={"id": "paid-1", "price_yen": 100}),
        list_spots()[1].model_copy(update={"id": "paid-2", "price_yen": 200}),
    ]
    request = TripRequest(
        message="大人2人で観光したい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        party=[PartyMember(kind="adult", count=2)],
    )

    itinerary = ItineraryPlanner(spots).plan(request)

    assert itinerary.total_cost_yen == (100 + 200 + 1500 + 1500) * 2
    assert any(item.spot.id == "estimated-meal" for item in itinerary.items)
    assert "店舗未指定の食事は、1人あたり1,500円で見積もっています。" in itinerary.assumptions


def test_planner_estimates_a_meal_after_three_visits() -> None:
    spot = list_spots()[1].model_copy(update={"visit_minutes": 30})
    spots = [spot.model_copy(update={"id": f"visit-{index}"}) for index in range(3)]
    request = TripRequest(
        message="一日観光したい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
    )

    itinerary = ItineraryPlanner(spots).plan(request)

    assert any(item.spot.id == "estimated-meal" for item in itinerary.items)
    assert itinerary.total_cost_yen == 3000


def test_planner_does_not_schedule_a_bar_for_lunch() -> None:
    def restaurant(spot_id: str, name: str) -> Spot:
        return Spot(
            id=spot_id,
            name=name,
            description=f"{name}です。",
            categories={"food"},
            open_time=time(11, 0),
            close_time=time(23, 0),
            visit_minutes=60,
            price_yen=1500,
            latitude=44.0206,
            longitude=144.2697,
            source=Source(
                name="テスト",
                url="https://example.com",
                retrieved_at=datetime(2026, 8, 6, 9, 0),
            ),
        )

    request = TripRequest(
        message="昼食を食べたい",
        start_at=datetime(2026, 8, 6, 11, 0),
        end_at=datetime(2026, 8, 6, 15, 0),
        travel_modes={TravelMode.WALK},
        interests={"food"},
        requested_meal_periods={MealPeriod.LUNCH},
        recommendation_seed=5,
    )

    itinerary = ItineraryPlanner([restaurant("bar", "BAR オホーツク")]).plan(request)

    assert all(item.kind != "meal" for item in itinerary.items)
    assert any(
        candidate.spot_id == "bar" and "ランチ営業" in candidate.reason
        for candidate in itinerary.excluded
    )


def test_planner_does_not_schedule_a_dessert_shop_as_a_meal() -> None:
    def restaurant(spot_id: str, name: str) -> Spot:
        return Spot(
            id=spot_id,
            name=name,
            description=f"{name}です。",
            categories={"food"},
            open_time=time(10, 0),
            close_time=time(21, 0),
            visit_minutes=60,
            price_yen=1500,
            latitude=44.0206,
            longitude=144.2697,
            source=Source(
                name="テスト",
                url="https://example.com",
                retrieved_at=datetime(2026, 8, 6, 9, 0),
            ),
        )

    spots = [restaurant("dessert-shop", "網走スイーツ工房"), restaurant("diner", "定食やまなみ")]
    request = TripRequest(
        message="昔食べたい",
        start_at=datetime(2026, 8, 6, 11, 0),
        end_at=datetime(2026, 8, 6, 21, 0),
        travel_modes={TravelMode.WALK},
        interests={"food"},
        requested_meal_periods={MealPeriod.LUNCH, MealPeriod.DINNER},
        recommendation_seed=5,
    )

    itinerary = ItineraryPlanner(spots).plan(request)
    dessert_only = ItineraryPlanner(spots[:1]).plan(request)

    meals = [item.spot.id for item in itinerary.items if item.kind == "meal"]
    assert meals
    assert "dessert-shop" not in meals
    assert all(item.kind != "meal" for item in dessert_only.items)


def test_planner_offers_activities_only_when_experiences_are_requested() -> None:
    activity = Spot(
        id="live-activity",
        name="流氷クルーズ体験",
        description="砕氷船の体験です。",
        categories={"activity", "unique experiences"},
        open_time=time(9, 0),
        close_time=time(12, 0),
        visit_minutes=90,
        price_yen=4000,
        latitude=44.021,
        longitude=144.2549,
        source=Source(
            name="テスト",
            url="https://example.com",
            retrieved_at=datetime(2026, 8, 6, 9, 0),
        ),
    )
    planner = ItineraryPlanner([activity])

    def plan_with(interests: set[str]) -> object:
        return planner.plan(
            TripRequest(
                message="観光したい",
                start_at=datetime(2026, 8, 6, 10, 0),
                end_at=datetime(2026, 8, 6, 18, 0),
                travel_modes={TravelMode.CAR},
                interests=interests,
                recommendation_seed=3,
            )
        )

    without_experiences = plan_with({"view"})
    with_experiences = plan_with({"view", "unique experiences"})

    assert all(item.spot.id != activity.id for item in without_experiences.items)
    assert any(
        candidate.spot_id == activity.id and "体験" in candidate.reason
        for candidate in without_experiences.excluded
    )
    assert all(candidate.spot_id != activity.id for candidate in with_experiences.excluded)


def test_planner_finds_every_spot_named_in_one_message() -> None:
    planner = ItineraryPlanner(list_spots())

    assert planner.find_spot_ids_in_message("流氷館と監獄を外してください") == [
        "drift-ice-museum",
        "prison-museum",
    ]
    assert planner.find_spot_ids_in_message("網走を変えて") == []


def test_planner_does_not_repeat_a_similar_activity() -> None:
    request = TripRequest(
        message="博物館めぐりをしたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.CAR},
        interests={"museum", "history", "culture"},
        recommendation_seed=7,
    )

    itinerary = ItineraryPlanner(list_spots()).plan(request)

    themes = [
        ItineraryPlanner._theme(item.spot) for item in itinerary.items if item.kind == "visit"
    ]
    assert themes
    assert len(themes) == len(set(themes))


def test_planner_finds_a_spot_from_an_abbreviated_name() -> None:
    planner = ItineraryPlanner(list_spots())

    assert planner.find_spot_id_in_message("流氷館を別の観光地に変えて") == "drift-ice-museum"
    assert planner.find_spot_id_in_message("監獄はやめてください") == "prison-museum"
    assert planner.find_spot_id_in_message("網走を変えて") is None


def test_planner_applies_meal_constraints_only_to_the_period_being_changed() -> None:
    def restaurant(spot_id: str, name: str, meal_tags: set[str]) -> Spot:
        return Spot(
            id=spot_id,
            name=name,
            description=f"{name}です。",
            categories={"food"},
            meal_tags=meal_tags,
            latitude=44.0206,
            longitude=144.2697,
            open_time=time(11, 0),
            close_time=time(21, 0),
            visit_minutes=60,
            price_yen=1500,
            source=Source(
                name="テスト",
                url="https://example.com",
                retrieved_at=datetime(2026, 8, 6, 9, 0),
            ),
        )

    spots = [
        restaurant("seafood-diner", "海鮮食堂", {"seafood"}),
        restaurant("meat-diner", "肉料理店", {"meat"}),
    ]
    request = TripRequest(
        message="昼食と夕食を食べたい",
        start_at=datetime(2026, 8, 6, 11, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        travel_modes={TravelMode.WALK},
        interests={"food"},
        required_meal_tags={"meat"},
        requested_meal_periods={MealPeriod.LUNCH, MealPeriod.DINNER},
        recommendation_seed=5,
    )

    itinerary = ItineraryPlanner(spots).plan(
        request,
        preserved_meal_spot_ids={MealPeriod.LUNCH: "seafood-diner"},
    )

    meals = [item for item in itinerary.items if item.kind == "meal"]
    assert [item.spot.id for item in meals] == ["seafood-diner", "meat-diner"]


def test_planner_excludes_a_restaurant_that_cannot_finish_before_closing() -> None:
    restaurant = Spot(
        id="closing-soon-restaurant",
        name="営業時間終了間際の食堂",
        description="閉店時刻が近い飲食店です。",
        categories={"food"},
        open_time=time(11, 0),
        close_time=time(17, 0),
        visit_minutes=60,
        price_yen=1200,
        source=Source(
            name="テスト",
            url="https://example.com",
            retrieved_at=datetime(2026, 8, 6, 9, 0),
        ),
    )
    request = TripRequest(
        message="夕食を食べたい",
        start_at=datetime(2026, 8, 6, 16, 30),
        end_at=datetime(2026, 8, 6, 19, 0),
        travel_modes={TravelMode.WALK},
        interests={"food"},
    )

    itinerary = ItineraryPlanner([restaurant]).plan(request)

    assert all(item.spot.id != restaurant.id for item in itinerary.items)
    assert any(candidate.spot_id == restaurant.id for candidate in itinerary.excluded)


def test_planner_does_not_schedule_a_dinner_only_restaurant_for_lunch() -> None:
    restaurant = Spot(
        id="dinner-only-restaurant",
        name="夜営業のみの食堂",
        description="夕食のみ提供する飲食店です。",
        categories={"food"},
        open_time=time(17, 0),
        close_time=time(21, 0),
        visit_minutes=60,
        price_yen=1200,
        source=Source(
            name="テスト",
            url="https://example.com",
            retrieved_at=datetime(2026, 8, 6, 9, 0),
        ),
    )
    request = TripRequest(
        message="昼食を食べたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.WALK},
        interests={"food"},
    )

    itinerary = ItineraryPlanner([restaurant]).plan(request)

    assert all(item.spot.id != restaurant.id for item in itinerary.items)
    assert any(candidate.spot_id == restaurant.id for candidate in itinerary.excluded)


def test_planner_uses_transit_when_walking_would_take_an_hour_or_more() -> None:
    distant_spot = list_spots()[0].model_copy(
        update={
            "id": "distant-spot",
            "latitude": 44.0555,
            "longitude": 144.1907,
        }
    )
    request = TripRequest(
        message="公共交通機関で景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.WALK, TravelMode.TRANSIT},
    )

    itinerary = ItineraryPlanner([distant_spot], _FixedTimetable(30)).plan(request)

    visit = next(item for item in itinerary.items if item.spot.id == distant_spot.id)
    assert visit.travel_minutes_by_mode[TravelMode.WALK] >= 60
    assert visit.travel_minutes == visit.travel_minutes_by_mode[TravelMode.TRANSIT]


def test_planner_omits_transit_when_no_valid_timetable_is_available() -> None:
    planner = ItineraryPlanner(list_spots())
    destination = list_spots()[0]

    assert TravelMode.TRANSIT not in planner._travel_minutes_by_mode(
        None, destination, datetime(2026, 8, 6, 13, 0)
    )


def test_planner_includes_a_return_to_abashiri_station_by_the_end_time() -> None:
    request = TripRequest(
        message="16時半までに網走駅へ戻りたい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 16, 30),
        travel_modes={TravelMode.TRANSIT},
    )

    itinerary = ItineraryPlanner(list_spots(), _FixedTimetable(15)).plan(request)

    return_item = itinerary.items[-1]
    assert return_item.kind == "return"
    assert return_item.spot.name == "網走駅へ戻る"
    assert return_item.end_at <= request.end_at


def test_planner_excludes_a_spot_that_cannot_return_before_the_end_time() -> None:
    distant_spot = list_spots()[0].model_copy(
        update={
            "id": "late-return-spot",
            "latitude": 44.0555,
            "longitude": 144.1907,
            "visit_minutes": 60,
        }
    )
    request = TripRequest(
        message="網走駅へ戻りたい",
        start_at=datetime(2026, 8, 6, 14, 0),
        end_at=datetime(2026, 8, 6, 16, 0),
        travel_modes={TravelMode.TRANSIT},
    )

    itinerary = ItineraryPlanner([distant_spot], _FixedTimetable(45)).plan(request)

    assert all(item.spot.id != distant_spot.id for item in itinerary.items)
    assert any(
        candidate.spot_id == distant_spot.id and "帰着時刻" in candidate.reason
        for candidate in itinerary.excluded
    )


def test_planner_excludes_a_distant_spot_when_only_walking_is_available() -> None:
    distant_spot = list_spots()[0].model_copy(
        update={
            "id": "walk-only-distant-spot",
            "latitude": 44.0555,
            "longitude": 144.1907,
        }
    )
    request = TripRequest(
        message="徒歩で景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.WALK},
    )

    itinerary = ItineraryPlanner([distant_spot]).plan(request)

    assert all(item.spot.id != distant_spot.id for item in itinerary.items)
    assert any(
        candidate.spot_id == distant_spot.id
        and "車・公共交通機関" in candidate.reason
        for candidate in itinerary.excluded
    )


def test_planner_excludes_spots_without_coordinates_instead_of_using_fixed_times() -> None:
    spot_without_coordinates = list_spots()[0].model_copy(
        update={"id": "spot-without-coordinates", "latitude": None, "longitude": None}
    )
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 18, 0),
        travel_modes={TravelMode.WALK, TravelMode.CAR},
    )

    itinerary = ItineraryPlanner([spot_without_coordinates]).plan(request)

    assert all(item.spot.id != spot_without_coordinates.id for item in itinerary.items)
    assert any(
        candidate.spot_id == spot_without_coordinates.id
        and "位置情報" in candidate.reason
        for candidate in itinerary.excluded
    )