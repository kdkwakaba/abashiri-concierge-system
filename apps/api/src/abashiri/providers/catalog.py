import json
from pathlib import Path

from abashiri.domain.models import Spot


class CatalogProvider:
    def __init__(self, catalog_path: Path) -> None:
        self._catalog_path = catalog_path

    def list_spots(self) -> list[Spot]:
        records = json.loads(self._catalog_path.read_text(encoding="utf-8"))
        return [Spot.model_validate(record) for record in records]

    def search(self, query: str, categories: set[str] | None = None) -> list[Spot]:
        normalized = query.casefold()
        category_filter = categories or set()
        return [
            spot
            for spot in self.list_spots()
            if (
                not category_filter or spot.categories & category_filter
            )
            and (not normalized or normalized in f"{spot.name} {spot.description}".casefold())
        ]