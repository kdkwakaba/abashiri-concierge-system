from datetime import datetime

from abashiri.domain.models import PartyMember, TravelMode, TripRequest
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