import json
import logging
import re
import ssl
from datetime import UTC, datetime, time
from html import unescape
from urllib.request import Request, urlopen

import truststore

from abashiri.domain.models import Source, Spot
from abashiri.providers.cached import TtlCache

logger = logging.getLogger(__name__)

class VisitAbashiriProvider:
    """Build a broad, current catalogue from Abashiri Tourism Association listings."""

    _base_url = "https://visit-abashiri.jp"
    _categories = {
        "scenery": ("view", "nature", 45, 0, False),
        "culture": ("culture", "museum", 75, 500, True),
        "play": ("activity", "unique experiences", 60, 1500, False),
        "meal": ("food", "restaurant", 60, 1800, True),
    }
    _drift_ice_keywords = ("流氷", "砕氷", "おーろら", "aurora", "drift ice")

    def __init__(self) -> None:
        self._cache: TtlCache[list[Spot]] = TtlCache(ttl_seconds=21600)

    def list_spots(self) -> list[Spot]:
        return self._cache.get_or_load("visit-abashiri-listings", self._load_spots)

    def _load_spots(self) -> list[Spot]:
        spots: list[Spot] = []
        seen_ids: set[str] = set()
        for category, details in self._categories.items():
            category_name, secondary_category, visit_minutes, price_yen, indoor = details
            try:
                listings = self._fetch_catalog(category)
            except OSError as error:
                logger.warning("Unable to load Visit Abashiri %s listing: %s", category, error)
                continue
            for listing in listings:
                permalink = listing.get("spotPermalink", "")
                name = listing.get("spotName", "").strip()
                if not permalink or not name:
                    continue
                hours, duration_minutes, coordinates = self._listing_details(category, permalink)
                if category in {"meal", "play"} and hours is None:
                    logger.warning(
                        "Skipping %s listing without verified hours: %s", category, name
                    )
                    continue
                spot_id = f"visit-abashiri-{category}-{permalink.rsplit('/', 1)[-1][:-5]}"
                if spot_id in seen_ids:
                    continue
                seen_ids.add(spot_id)
                description = self._engaging_description(
                    category, name, listing.get("spotHeading", "").strip()
                )
                listing_text = f"{name} {description} {listing.get('spotGenre', '')}"
                meal_tags = self._meal_tags(listing_text)
                spots.append(
                    Spot(
                        id=spot_id,
                        name=name,
                        description=description,
                        categories={
                            category_name,
                            secondary_category,
                            *self._genre_tags(listing.get("spotGenre", "")),
                        },
                        open_time=hours[0] if hours else time(9, 0),
                        close_time=hours[1] if hours else time(17, 0),
                        visit_minutes=duration_minutes or visit_minutes,
                        price_yen=price_yen,
                        latitude=coordinates[0] if coordinates else None,
                        longitude=coordinates[1] if coordinates else None,
                        indoor=indoor,
                        meal_tags=meal_tags,
                        available_months=self._available_months(category, listing_text),
                        source=Source(
                            name="網走観光協会 おいしいまち網走",
                            url=f"{self._base_url}{permalink}",
                            retrieved_at=datetime.now(UTC),
                            needs_confirmation=True,
                        ),
                    )
                )
        return spots

    def _listing_details(
        self, category: str, permalink: str
    ) -> tuple[tuple[time, time] | None, int | None, tuple[float, float] | None]:
        try:
            page = self._fetch_text(f"{self._base_url}{permalink}")
        except OSError as error:
            logger.warning("Unable to load Visit Abashiri listing details %s: %s", permalink, error)
            return None, None, None
        return self._parse_hours(page, category), self._parse_duration_minutes(page), (
            self._parse_coordinates(page)
        )

    @staticmethod
    def _parse_hours(page: str, category: str = "meal") -> tuple[time, time] | None:
        text = unescape(re.sub(r"<[^>]+>", " ", page))
        # Restaurant pages often quote nearby facility hours, so only trust serving hours.
        labels = (
            r"営業時間|営業|ランチ営業|ランチタイム|Business hours"
            if category == "meal"
            else (
                r"営業時間|開館時間|開園時間|受付時間|利用時間|運航時間|体験時間"
                r"|Business hours|Opening hours|Hours"
            )
        )
        match = re.search(
            rf"(?:{labels})\s*(\d{{1,2}}:\d{{2}})\s*[～〜~-]\s*(\d{{1,2}}:\d{{2}})",
            text,
            re.IGNORECASE,
        )
        if match is None:
            return None
        try:
            opens, closes = (
                time(int(value.split(":")[0]), int(value.split(":")[1]))
                for value in match.groups()
            )
        except ValueError:
            return None
        return (opens, closes)

    @staticmethod
    def _parse_duration_minutes(page: str) -> int | None:
        text = unescape(re.sub(r"<[^>]+>", " ", page))
        match = re.search(
            r"(?:所要時間|所要|体験時間)\s*(?:は|：|:)?\s*約?\s*"
            r"(?:(\d{1,2})\s*時間)?\s*(?:(\d{1,3})\s*分)?",
            text,
        )
        if match is None or not any(match.groups()):
            return None
        minutes = int(match.group(1) or 0) * 60 + int(match.group(2) or 0)
        return minutes if 0 < minutes <= 480 else None

    @staticmethod
    def _parse_coordinates(page: str) -> tuple[float, float] | None:
        match = re.search(r"!2d(\d+\.\d+)!3d(\d+\.\d+)", page)
        if match is None:
            return None
        longitude, latitude = (float(value) for value in match.groups())
        return latitude, longitude

    @staticmethod
    def _fetch_catalog(category: str) -> list[dict[str, str]]:
        data = VisitAbashiriProvider._fetch_json(
            f"{VisitAbashiriProvider._base_url}/js/spot/{category}.json"
        )
        return data if isinstance(data, list) else []

    @staticmethod
    def _genre_tags(genre: str) -> set[str]:
        """Keep the listing genre so planning can tell bars and sweet shops apart."""
        return {
            token
            for token in (part.strip().casefold() for part in re.split(r"[、,/／・\s]+", genre))
            if 0 < len(token) <= 20
        }

    @staticmethod
    def _meal_tags(text: str) -> set[str]:
        normalized = text.casefold()
        seafood_words = ("seafood", "sushi", "crab", "scallop", "fish", "寿司", "海鮮", "カニ")
        meat_words = (
            "meat",
            "steak",
            "yakiniku",
            "jingisukan",
            "肉",
            "ステーキ",
            "焼肉",
            "ジンギスカン",
            "ハンバーグ",
            "とんかつ",
            "からあげ",
            "唐揚げ",
        )
        tags = set()
        if any(word in normalized for word in seafood_words):
            tags.add("seafood")
        if any(word in normalized for word in meat_words):
            tags.add("meat")
        return tags

    @classmethod
    def _available_months(cls, category: str, text: str) -> set[int]:
        normalized = text.casefold()
        if category in {"play", "scenery"} and any(
            word in normalized for word in cls._drift_ice_keywords
        ):
            return {1, 2}
        return set()

    @staticmethod
    def _engaging_description(category: str, name: str, heading: str) -> str:
        invitation = {
            "scenery": "季節と時間で表情を変える網走らしい景色を、ゆっくり五感で味わえる場所です。",
            "culture": "網走にしかない歴史と文化に触れ、旅の記憶に残る発見を持ち帰れます。",
            "play": "その土地ならではの体験を通じて、眺めるだけではない網走の魅力を感じられます。",
            "meal": (
                "土地の恵みを味わいながら、次の目的地への期待をふくらませる"
                "食事のひとときです。"
            ),
        }[category]
        return f"{heading or f'{name}は網走観光協会掲載のおすすめです。'} {invitation}"

    @staticmethod
    def _fetch_json(url: str) -> object:
        return json.loads(VisitAbashiriProvider._fetch_text(url))

    @staticmethod
    def _fetch_text(url: str) -> str:
        ssl_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        request = Request(url, headers={"User-Agent": "AbashiriConcierge/1.0"})
        with urlopen(request, timeout=10, context=ssl_context) as response:  # noqa: S310
            return response.read().decode("utf-8")