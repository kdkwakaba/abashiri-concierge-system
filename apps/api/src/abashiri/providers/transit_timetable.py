import csv
import io
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from math import asin, ceil, cos, radians, sin, sqrt
from pathlib import Path
from zipfile import ZipFile


@dataclass(frozen=True)
class _Connection:
    departure_seconds: int
    arrival_seconds: int
    origin_stop_id: str
    destination_stop_id: str
    service_id: str


class TransitTimetableProvider:
    """Finds the earliest GTFS-JP journey from static timetable data."""

    _WALKING_SPEED_KMH = 4.5

    def __init__(
        self,
        stops: dict[str, tuple[float, float]],
        connections: list[_Connection],
        calendar: dict[str, dict[str, str]],
        calendar_dates: dict[tuple[str, date], int],
        feed_start_date: date | None,
        feed_end_date: date | None,
        maximum_stop_walk_meters: int = 750,
    ) -> None:
        self._stops = stops
        self._connections = sorted(connections, key=lambda connection: connection.departure_seconds)
        self._calendar = calendar
        self._calendar_dates = calendar_dates
        self._feed_start_date = feed_start_date
        self._feed_end_date = feed_end_date
        self._maximum_stop_walk_meters = maximum_stop_walk_meters

    @classmethod
    def from_zip(
        cls, path: Path, maximum_stop_walk_meters: int = 750
    ) -> "TransitTimetableProvider":
        with ZipFile(path) as archive:
            rows = {
                name: cls._read_csv(archive, name)
                for name in (
                    "stops.txt",
                    "trips.txt",
                    "stop_times.txt",
                    "calendar.txt",
                    "calendar_dates.txt",
                    "feed_info.txt",
                )
                if name in archive.namelist()
            }
        required_files = {"stops.txt", "trips.txt", "stop_times.txt"}
        if not required_files <= rows.keys():
            missing = ", ".join(sorted(required_files - rows.keys()))
            raise ValueError(f"GTFS に必須ファイルがありません: {missing}")

        stops = {
            row["stop_id"]: (float(row["stop_lat"]), float(row["stop_lon"]))
            for row in rows["stops.txt"]
            if row.get("stop_id") and row.get("stop_lat") and row.get("stop_lon")
        }
        services_by_trip = {
            row["trip_id"]: row["service_id"]
            for row in rows["trips.txt"]
            if row.get("trip_id") and row.get("service_id")
        }
        stop_times_by_trip: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in rows["stop_times.txt"]:
            if row.get("trip_id") in services_by_trip:
                stop_times_by_trip[row["trip_id"]].append(row)
        connections = []
        for trip_id, stop_times in stop_times_by_trip.items():
            ordered = sorted(stop_times, key=lambda row: int(row["stop_sequence"]))
            for origin, destination in zip(ordered, ordered[1:], strict=False):
                if origin.get("departure_time") and destination.get("arrival_time"):
                    connections.append(
                        _Connection(
                            cls._parse_time(origin["departure_time"]),
                            cls._parse_time(destination["arrival_time"]),
                            origin["stop_id"],
                            destination["stop_id"],
                            services_by_trip[trip_id],
                        )
                    )
        calendar = {
            row["service_id"]: row for row in rows.get("calendar.txt", []) if row.get("service_id")
        }
        calendar_dates = {
            (row["service_id"], cls._parse_date(row["date"])): int(row["exception_type"])
            for row in rows.get("calendar_dates.txt", [])
            if row.get("service_id") and row.get("date") and row.get("exception_type")
        }
        feed_info = rows.get("feed_info.txt", [])
        feed_start_date = (
            cls._parse_date(feed_info[0]["feed_start_date"])
            if feed_info and feed_info[0].get("feed_start_date")
            else None
        )
        feed_end_date = (
            cls._parse_date(feed_info[0]["feed_end_date"])
            if feed_info and feed_info[0].get("feed_end_date")
            else None
        )
        return cls(
            stops,
            connections,
            calendar,
            calendar_dates,
            feed_start_date,
            feed_end_date,
            maximum_stop_walk_meters,
        )

    def travel_minutes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
        departure_at: datetime,
    ) -> int | None:
        service_date = departure_at.date()
        if not self._is_feed_valid_for(service_date):
            return None
        active_services = self._active_services(service_date)
        earliest_arrival_by_stop = self._nearby_stop_arrivals(origin, departure_at)
        if not active_services or not earliest_arrival_by_stop:
            return None
        for connection in self._connections:
            if connection.service_id not in active_services:
                continue
            earliest_departure = earliest_arrival_by_stop.get(connection.origin_stop_id)
            if (
                earliest_departure is not None
                and earliest_departure <= connection.departure_seconds
            ):
                current_arrival = earliest_arrival_by_stop.get(connection.destination_stop_id)
                if current_arrival is None or connection.arrival_seconds < current_arrival:
                    earliest_arrival_by_stop[connection.destination_stop_id] = (
                        connection.arrival_seconds
                    )
        destination_walks = self._nearby_stop_walk_minutes(destination)
        arrival_seconds = min(
            (
                earliest_arrival_by_stop[stop_id] + walk_minutes * 60
                for stop_id, walk_minutes in destination_walks.items()
                if stop_id in earliest_arrival_by_stop
            ),
            default=None,
        )
        if arrival_seconds is None:
            return None
        departure_seconds = (
            departure_at.hour * 3600 + departure_at.minute * 60 + departure_at.second
        )
        return ceil((arrival_seconds - departure_seconds) / 60)

    def _is_feed_valid_for(self, service_date: date) -> bool:
        return (self._feed_start_date is None or self._feed_start_date <= service_date) and (
            self._feed_end_date is None or service_date <= self._feed_end_date
        )

    def _active_services(self, service_date: date) -> set[str]:
        weekday = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[
            service_date.weekday()
        ]
        active = {
            service_id
            for service_id, rule in self._calendar.items()
            if rule.get(weekday) == "1"
            and self._parse_date(rule["start_date"])
            <= service_date
            <= self._parse_date(rule["end_date"])
        }
        for (service_id, exception_date), exception_type in self._calendar_dates.items():
            if exception_date == service_date:
                if exception_type == 1:
                    active.add(service_id)
                elif exception_type == 2:
                    active.discard(service_id)
        return active

    def _nearby_stop_arrivals(
        self, coordinates: tuple[float, float], departure_at: datetime
    ) -> dict[str, int]:
        departure_seconds = (
            departure_at.hour * 3600 + departure_at.minute * 60 + departure_at.second
        )
        return {
            stop_id: departure_seconds + walk_minutes * 60
            for stop_id, walk_minutes in self._nearby_stop_walk_minutes(coordinates).items()
        }

    def _nearby_stop_walk_minutes(self, coordinates: tuple[float, float]) -> dict[str, int]:
        return {
            stop_id: ceil(distance_meters / 1000 / self._WALKING_SPEED_KMH * 60)
            for stop_id, stop_coordinates in self._stops.items()
            if (distance_meters := self._distance_meters(coordinates, stop_coordinates))
            <= self._maximum_stop_walk_meters
        }

    @staticmethod
    def _read_csv(archive: ZipFile, name: str) -> list[dict[str, str]]:
        with archive.open(name) as file:
            return list(csv.DictReader(io.TextIOWrapper(file, encoding="utf-8-sig")))

    @staticmethod
    def _parse_date(value: str) -> date:
        return datetime.strptime(value, "%Y%m%d").date()

    @staticmethod
    def _parse_time(value: str) -> int:
        hours, minutes, seconds = (int(part) for part in value.split(":"))
        return hours * 3600 + minutes * 60 + seconds

    @staticmethod
    def _distance_meters(origin: tuple[float, float], destination: tuple[float, float]) -> float:
        origin_latitude, origin_longitude = map(radians, origin)
        destination_latitude, destination_longitude = map(radians, destination)
        latitude_delta = destination_latitude - origin_latitude
        longitude_delta = destination_longitude - origin_longitude
        haversine = (
            sin(latitude_delta / 2) ** 2
            + cos(origin_latitude) * cos(destination_latitude) * sin(longitude_delta / 2) ** 2
        )
        return 6371000 * 2 * asin(sqrt(haversine))
