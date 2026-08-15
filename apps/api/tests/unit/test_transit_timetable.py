import csv
import io
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from abashiri.providers.transit_timetable import TransitTimetableProvider


def _write_gtfs(path: Path) -> None:
    files = {
        "stops.txt": [
            {
                "stop_id": "station",
                "stop_name": "Station",
                "stop_lat": "44.0206",
                "stop_lon": "144.2546",
            },
            {
                "stop_id": "museum",
                "stop_name": "Museum",
                "stop_lat": "44.0500",
                "stop_lon": "144.2700",
            },
        ],
        "trips.txt": [{"route_id": "route", "service_id": "weekday", "trip_id": "morning"}],
        "stop_times.txt": [
            {
                "trip_id": "morning",
                "arrival_time": "10:10:00",
                "departure_time": "10:10:00",
                "stop_id": "station",
                "stop_sequence": "1",
            },
            {
                "trip_id": "morning",
                "arrival_time": "10:30:00",
                "departure_time": "10:30:00",
                "stop_id": "museum",
                "stop_sequence": "2",
            },
        ],
        "calendar.txt": [
            {
                "service_id": "weekday",
                "monday": "1",
                "tuesday": "1",
                "wednesday": "1",
                "thursday": "1",
                "friday": "1",
                "saturday": "0",
                "sunday": "0",
                "start_date": "20260101",
                "end_date": "20261231",
            }
        ],
        "feed_info.txt": [{"feed_start_date": "20260101", "feed_end_date": "20261231"}],
    }
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, rows in files.items():
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
            archive.writestr(name, output.getvalue())


def test_timetable_uses_the_next_available_official_trip(tmp_path: Path) -> None:
    path = tmp_path / "test.zip"
    _write_gtfs(path)
    provider = TransitTimetableProvider.from_zip(path)

    assert (
        provider.travel_minutes(
            (44.0206, 144.2546), (44.0500, 144.2700), datetime(2026, 8, 6, 10, 0)
        )
        == 30
    )


def test_timetable_rejects_a_non_service_day_and_the_last_departure(tmp_path: Path) -> None:
    path = tmp_path / "test.zip"
    _write_gtfs(path)
    provider = TransitTimetableProvider.from_zip(path)

    assert (
        provider.travel_minutes(
            (44.0206, 144.2546), (44.0500, 144.2700), datetime(2026, 8, 8, 10, 0)
        )
        is None
    )
    assert (
        provider.travel_minutes(
            (44.0206, 144.2546), (44.0500, 144.2700), datetime(2026, 8, 6, 10, 11)
        )
        is None
    )
