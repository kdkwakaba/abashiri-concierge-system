from datetime import datetime, time

from abashiri.domain.models import Source, Spot

_SOURCE = Source(
    name="網走観光協会（モックデータ）",
    url="https://www.abashiri.jp/",
    retrieved_at=datetime(2026, 8, 1, 9, 0),
    needs_confirmation=True,
)


def list_spots() -> list[Spot]:
    """Return a deterministic catalogue for development and demos."""
    return [
        Spot(
            id="drift-ice-museum",
            name="オホーツク流氷館",
            description="流氷とオホーツク海をテーマにした展示施設です。",
            categories={"view", "museum", "indoor"},
            open_time=time(8, 30),
            close_time=time(18, 0),
            visit_minutes=60,
            price_yen=1000,
            latitude=44.0198,
            longitude=144.2654,
            indoor=True,
            source=_SOURCE,
        ),
        Spot(
            id="tentozan-observatory",
            name="天都山展望台",
            description="網走湖とオホーツク海を望む展望スポットです。",
            categories={"view", "nature"},
            open_time=time(8, 30),
            close_time=time(18, 0),
            visit_minutes=35,
            price_yen=0,
            latitude=44.0195,
            longitude=144.2653,
            source=_SOURCE,
        ),
        Spot(
            id="prison-museum",
            name="博物館網走監獄",
            description="網走の歴史を伝える野外博物館です。",
            categories={"museum", "history"},
            open_time=time(9, 0),
            close_time=time(17, 0),
            visit_minutes=90,
            price_yen=1500,
            latitude=44.0201,
            longitude=144.2680,
            source=_SOURCE,
        ),
        Spot(
            id="ryuhyo-kaido",
            name="道の駅 流氷街道網走",
            description="港に近い休憩・食事スポットです。",
            categories={"food", "view"},
            open_time=time(9, 0),
            close_time=time(18, 30),
            visit_minutes=50,
            price_yen=1200,
            latitude=44.0213,
            longitude=144.2543,
            meal_tags={"seafood"},
            source=_SOURCE,
        ),
        Spot(
            id="hokuten-no-oka",
            name="北天の丘 あばしり湖鶴雅リゾート",
            description="網走湖周辺で温かい食事を楽しめる候補です。",
            categories={"food", "lake"},
            open_time=time(11, 0),
            close_time=time(20, 0),
            visit_minutes=60,
            price_yen=2200,
            latitude=43.9920,
            longitude=144.2440,
            meal_tags={"cooked"},
            source=_SOURCE,
        ),
    ]