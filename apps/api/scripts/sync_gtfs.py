"""Download the approved official GTFS-JP feed for local timetable routing."""

import argparse
import csv
import hashlib
import io
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile

from abashiri.providers.transit_timetable import TransitTimetableProvider

_DEFAULT_URL = (
    "https://ckan.hoda.jp/dataset/24d1dd70-5395-4d6b-b41f-0d83e8eabdb9/"
    "resource/c84abf64-f7ba-4d22-8cc1-acac7adbdc6f/download/abashiri_bus.zip"
)
_DEFAULT_OUTPUT = Path(__file__).parents[1] / "data" / "gtfs" / "abashiri_bus.zip"


def _feed_period(path: Path) -> dict[str, str | None]:
    with ZipFile(path) as archive:
        if "feed_info.txt" not in archive.namelist():
            return {"feed_start_date": None, "feed_end_date": None}
        with archive.open("feed_info.txt") as file:
            feed_info = next(csv.DictReader(io.TextIOWrapper(file, encoding="utf-8-sig")), {})
    return {
        "feed_start_date": feed_info.get("feed_start_date"),
        "feed_end_date": feed_info.get("feed_end_date"),
    }


def _write_manifest(output: Path, source_url: str) -> None:
    manifest_path = output.parent / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.update(
        {
            "download_url": source_url,
            "output_file": output.name,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "sha256": hashlib.file_digest(output.open("rb"), "sha256").hexdigest(),
            **_feed_period(output),
        }
    )
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=_DEFAULT_URL)
    parser.add_argument("--output", type=Path, default=_DEFAULT_OUTPUT)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, suffix=".zip", delete=False) as temporary:
        temporary_path = Path(temporary.name)
        with urlopen(args.url, timeout=30) as response:
            shutil.copyfileobj(response, temporary)
    try:
        TransitTimetableProvider.from_zip(temporary_path)
        temporary_path.replace(args.output)
        _write_manifest(args.output, args.url)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    main()