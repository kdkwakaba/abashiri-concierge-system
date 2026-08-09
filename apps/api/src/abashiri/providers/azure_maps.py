import json
import os
from urllib.parse import urlencode
from urllib.request import urlopen

from abashiri.resilience import CircuitBreaker, retry


class AzureMapsProvider:
    def __init__(self, subscription_key: str | None = None) -> None:
        self._subscription_key = subscription_key or os.getenv("AZURE_MAPS_SUBSCRIPTION_KEY")
        self._breaker = CircuitBreaker()

    def route_minutes(self, start: str, end: str) -> int | None:
        if not self._subscription_key:
            return None
        query = urlencode(
            {
                "api-version": "1.0",
                "query": f"{start}:{end}",
                "subscription-key": self._subscription_key,
            }
        )
        url = f"https://atlas.microsoft.com/route/directions/json?{query}"
        try:
            def request_route() -> dict[str, object]:
                with urlopen(url, timeout=5) as response:  # noqa: S310
                    return json.load(response)

            body = self._breaker.call(lambda: retry(request_route))
            return round(body["routes"][0]["summary"]["travelTimeInSeconds"] / 60)
        except (OSError, KeyError, IndexError, TypeError, ValueError, RuntimeError):
            return None

    def search(self, query: str) -> list[dict[str, object]]:
        return self._get_json("search/poi/json", {"query": query}).get("results", [])

    def weather(self, coordinates: str) -> dict[str, object] | None:
        results = self._get_json("weather/currentConditions/json", {"query": coordinates}).get(
            "results", []
        )
        return results[0] if results else None

    def _get_json(self, path: str, parameters: dict[str, str]) -> dict[str, object]:
        if not self._subscription_key:
            return {}
        query = urlencode(
            {"api-version": "1.1", **parameters, "subscription-key": self._subscription_key}
        )
        try:
            with urlopen(f"https://atlas.microsoft.com/{path}?{query}", timeout=5) as response:  # noqa: S310
                return json.load(response)
        except (OSError, ValueError):
            return {}