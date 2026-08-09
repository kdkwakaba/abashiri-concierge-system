from pathlib import Path

from abashiri.providers.catalog import CatalogProvider


def main() -> None:
    catalog_path = Path(__file__).parents[1] / "data" / "seed" / "spots.json"
    spots = CatalogProvider(catalog_path).list_spots()
    if not spots:
        raise ValueError("catalog must include at least one spot")
    for spot in spots:
        if not spot.source.url.startswith("https://"):
            raise ValueError(f"{spot.id}: source URL must use HTTPS")
        if not spot.source.needs_confirmation and not spot.source.retrieved_at:
            raise ValueError(f"{spot.id}: verified records require a retrieval timestamp")
    print(f"validated {len(spots)} catalog records")


if __name__ == "__main__":
    main()