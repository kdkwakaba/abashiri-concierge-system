import os
from datetime import timedelta, timezone
from pathlib import Path

APPLICATION_ROOT = Path(__file__).parents[2]
ABASHIRI_TIMEZONE = timezone(timedelta(hours=9), name="JST")
DEFAULT_START_HOUR = 10
DEFAULT_END_HOUR = 20
DEFAULT_DEPARTURE_LOCATION = "網走駅"
DEFAULT_RETURN_LOCATION = "網走駅"
DEFAULT_CORS_ORIGINS = "http://localhost:5173"
DEFAULT_COSMOS_DATABASE = "concierge"
DEFAULT_PLAN_TTL_SECONDS = 86400
DEFAULT_HTTP_TIMEOUT_SECONDS = 5
ENV_API_CORS_ORIGINS = "API_CORS_ORIGINS"
ENV_AZURE_CLIENT_ID = "AZURE_CLIENT_ID"
ENV_AZURE_COSMOS_DATABASE = "AZURE_COSMOS_DATABASE"
ENV_AZURE_COSMOS_ENDPOINT = "AZURE_COSMOS_ENDPOINT"
ENV_AZURE_FOUNDRY_ENDPOINT = "AZURE_FOUNDRY_ENDPOINT"
ENV_AZURE_FOUNDRY_MODEL_DEPLOYMENT = "AZURE_FOUNDRY_MODEL_DEPLOYMENT"
ENV_PLAN_TTL_SECONDS = "ABASHIRI_PLAN_TTL_SECONDS"
DEFAULT_CATALOG_PATH = APPLICATION_ROOT / "data" / "seed" / "spots.json"
DEFAULT_GTFS_PATH = APPLICATION_ROOT / "data" / "gtfs" / "abashiri_bus.zip"


def environment_flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() == "true"


def environment_path(name: str, default: Path) -> Path:
    return Path(os.getenv(name, default))


def environment_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default