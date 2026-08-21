from datetime import datetime, time

import pytest
from abashiri.domain.models import TravelMode, TripRequest
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.providers.visit_abashiri import VisitAbashiriProvider


def test_visit_abashiri_provider_ignores_facility_hours_on_restaurant_pages() -> None:
    page = "<p>営業時間 17:30～23:00</p><p>開館時間 9:00～17:00</p>"

    assert VisitAbashiriProvider._parse_hours(page, "meal") == (time(17, 30), time(23, 0))
    assert VisitAbashiriProvider._parse_hours("<p>開館時間 9:00～17:00</p>", "meal") is None
    assert VisitAbashiriProvider._parse_hours("<p>受付時間 9:00～12:00</p>", "play") == (
        time(9, 0),
        time(12, 0),
    )


def test_visit_abashiri_provider_reads_activity_hours_and_duration() -> None:
    page = (
        "<p>営業時間 9:00～12:00</p><p>所要時間 約90分</p>"
    )

    assert VisitAbashiriProvider._parse_hours(page) == (time(9, 0), time(12, 0))
    assert VisitAbashiriProvider._parse_duration_minutes(page) == 90
    assert VisitAbashiriProvider._parse_hours("<p>体験の紹介</p>") is None


def test_visit_abashiri_provider_tags_meat_and_seafood_listings() -> None:
    assert VisitAbashiriProvider._meal_tags("網走商店 ジンギスカンを提供") == {"meat"}
    assert VisitAbashiriProvider._meal_tags("海鮮丼の店") == {"seafood"}
    assert VisitAbashiriProvider._meal_tags("寿司と焼肉") == {"seafood", "meat"}
    assert VisitAbashiriProvider._meal_tags("カフェ") == set()


def test_visit_abashiri_provider_uses_verified_meal_listing_hours(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_fetch(category: str) -> list[dict[str, str]]:
        return [
            {
                "spotName": f"Sample {category} listing",
                "spotHeading": f"Sample description for {category}",
                "spotPermalink": f"/{category}/abc123.html",
                "spotGenre": "Seafood" if category == "meal" else "",
            }
        ]

    monkeypatch.setattr(VisitAbashiriProvider, "_fetch_catalog", staticmethod(fake_fetch))
    monkeypatch.setattr(
        VisitAbashiriProvider,
        "_fetch_text",
        staticmethod(lambda _: "営業時間 17:30～23:00（LO.22:30）"),
    )

    spots = VisitAbashiriProvider().list_spots()

    assert len(spots) == 4
    assert {"view", "culture", "activity", "food"} <= {
        category for spot in spots for category in spot.categories
    }
    assert any("food" in spot.categories for spot in spots)
    assert all(spot.source.url.startswith("https://visit-abashiri.jp/") for spot in spots)
    meal = next(spot for spot in spots if "food" in spot.categories)
    assert (meal.open_time, meal.close_time) == (time(17, 30), time(23, 0))


def test_visit_abashiri_provider_extracts_coordinates_from_official_map() -> None:
    coordinates = VisitAbashiriProvider._parse_coordinates(
        '<iframe src="https://www.google.com/maps/embed?pb=!1m3!2d144.2657724!3d44.0210666" />'
    )

    assert coordinates == (44.0210666, 144.2657724)


def test_visit_abashiri_provider_excludes_meals_without_verified_hours(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_fetch(category: str) -> list[dict[str, str]]:
        return [
            {
                "spotName": f"Sample {category} listing",
                "spotHeading": f"Sample description for {category}",
                "spotPermalink": f"/{category}/abc123.html",
                "spotGenre": "",
            }
        ]

    monkeypatch.setattr(VisitAbashiriProvider, "_fetch_catalog", staticmethod(fake_fetch))
    monkeypatch.setattr(
        VisitAbashiriProvider, "_fetch_text", staticmethod(lambda _: "営業時間未掲載")
    )

    spots = VisitAbashiriProvider().list_spots()

    assert all("food" not in spot.categories for spot in spots)


def test_visit_abashiri_provider_limits_live_drift_ice_activities_to_winter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_fetch(category: str) -> list[dict[str, str]]:
        return [
            {
                "spotName": "流氷観光砕氷船",
                "spotHeading": "流氷を観察する体験です。",
                "spotPermalink": f"/{category}/drift-ice.html",
                "spotGenre": "船上体験",
            }
        ]

    monkeypatch.setattr(VisitAbashiriProvider, "_fetch_catalog", staticmethod(fake_fetch))
    monkeypatch.setattr(
        VisitAbashiriProvider,
        "_fetch_text",
        staticmethod(lambda _: "営業時間 9:00～16:00"),
    )

    spots = VisitAbashiriProvider().list_spots()
    activity = next(spot for spot in spots if "activity" in spot.categories)

    assert activity.available_months == {1, 2}


def test_visit_abashiri_provider_limits_live_drift_ice_scenery_to_winter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_fetch(category: str) -> list[dict[str, str]]:
        if category != "scenery":
            return []
        return [
            {
                "spotName": "流氷",
                "spotHeading": "真っ白なオホーツク海を覆う流氷です。",
                "spotPermalink": "/scenery/0eeee11166e0f836b811211c666c796fccdb8600.html",
                "spotGenre": "景観",
            }
        ]

    monkeypatch.setattr(VisitAbashiriProvider, "_fetch_catalog", staticmethod(fake_fetch))

    spots = VisitAbashiriProvider().list_spots()

    assert len(spots) == 1
    assert spots[0].available_months == {1, 2}


def test_planner_reserves_a_meal_slot_when_the_trip_includes_lunch() -> None:
    provider_spots = [
        *[
            _spot("view", index, 75, 0, {"view"})
            for index in range(3)
        ],
        _spot("meal", 1, 60, 1800, {"food", "restaurant"}),
    ]
    request = TripRequest(
        message="景色を見たい",
        start_at=datetime(2026, 8, 6, 10, 30),
        end_at=datetime(2026, 8, 6, 15, 0),
        travel_modes={TravelMode.WALK},
        interests={"view"},
    )

    itinerary = ItineraryPlanner(provider_spots).plan(request)

    meal_item = next(item for item in itinerary.items if item.kind == "meal")
    assert meal_item.start_at.hour == 12
    assert meal_item.selection_reason.startswith("食事時間を確保")


def _spot(
    category: str,
    index: int,
    visit_minutes: int,
    price_yen: int,
    categories: set[str],
):
    from datetime import time

    from abashiri.domain.models import Source, Spot

    return Spot(
        id=f"{category}-{index}",
        name=f"{category}-{index}",
        description="test spot",
        categories=categories,
        open_time=time(9, 0),
        close_time=time(21, 0),
        visit_minutes=visit_minutes,
        price_yen=price_yen,
        latitude=44.0200,
        longitude=144.2600 + index / 10_000,
        source=Source(
            name="test",
            url="https://visit-abashiri.jp/en/",
            retrieved_at=datetime(2026, 8, 8),
            needs_confirmation=True,
        ),
    )