from datetime import datetime, time

from abashiri.domain.models import PartyMember, Source, Spot, TravelMode, TripRequest
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.providers.mock_catalog import list_spots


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
        item.travel_minutes_by_mode == {TravelMode.WALK: 20, TravelMode.CAR: 12}
        for item in itinerary.items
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

    assert [item.start_at.date() for item in itinerary.items] == [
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
    )

    itinerary = ItineraryPlanner(spots).plan(request)

    assert len(itinerary.alternatives) == 1
    alternative = itinerary.alternatives[0]
    assert alternative.spot.id == "alternative-3"
    assert alternative.start_at < alternative.end_at
    assert alternative.travel_minutes_by_mode == {
        TravelMode.WALK: 20,
        TravelMode.CAR: 12,
    }
    assert "入れ替えても" in alternative.selection_reason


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


def test_planner_does_not_apply_a_budget_cap_when_it_is_not_specified() -> None:
    expensive_spot = list_spots()[0].model_copy(update={"price_yen": 10000})
    request = TripRequest(
        message="予算は決めていません",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        budget_yen=None,
    )

    itinerary = ItineraryPlanner([expensive_spot]).plan(request)

    assert [item.spot.id for item in itinerary.items] == [expensive_spot.id]


def test_planner_excludes_spots_outside_their_available_season() -> None:
    drift_ice_cruise = list_spots()[0].model_copy(
        update={"id": "aurora-drift-ice-cruise", "available_months": {1, 2, 3, 4}}
    )
    request = TripRequest(
        message="流氷を見たい",
        start_at=datetime(2026, 8, 6, 10, 0),
        end_at=datetime(2026, 8, 6, 20, 0),
        interests={"view"},
    )

    itinerary = ItineraryPlanner([drift_ice_cruise]).plan(request)

    assert not itinerary.items
    assert itinerary.excluded[0].reason == "この時期は営業・見頃の対象外です"


def test_planner_includes_spots_during_their_available_season() -> None:
    drift_ice_cruise = list_spots()[0].model_copy(
        update={"id": "aurora-drift-ice-cruise", "available_months": {1, 2, 3, 4}}
    )
    request = TripRequest(
        message="流氷を見たい",
        start_at=datetime(2026, 2, 6, 10, 0),
        end_at=datetime(2026, 2, 6, 20, 0),
        interests={"view"},
    )

    itinerary = ItineraryPlanner([drift_ice_cruise]).plan(request)

    assert [item.spot.id for item in itinerary.items] == [drift_ice_cruise.id]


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