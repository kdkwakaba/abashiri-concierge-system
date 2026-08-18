import os
from collections.abc import MutableMapping
from uuid import uuid4

from abashiri.config import (
    DEFAULT_COSMOS_DATABASE,
    DEFAULT_PLAN_TTL_SECONDS,
    ENV_AZURE_COSMOS_DATABASE,
    ENV_AZURE_COSMOS_ENDPOINT,
    ENV_PLAN_TTL_SECONDS,
    environment_int,
)
from abashiri.domain.models import ConversationResponse


class PlanStore:
    """Persist plans in Cosmos when configured, otherwise retain them in memory."""

    def __init__(self) -> None:
        self._memory: MutableMapping[str, dict[str, object]] = {}
        self._container = self._create_cosmos_container()

    @staticmethod
    def _create_cosmos_container() -> object | None:
        endpoint = os.getenv(ENV_AZURE_COSMOS_ENDPOINT)
        if not endpoint:
            return None
        try:
            from azure.cosmos import CosmosClient
            from azure.identity import DefaultAzureCredential, ManagedIdentityCredential

            client_id = os.getenv("AZURE_CLIENT_ID")
            credential = (
                ManagedIdentityCredential(client_id=client_id)
                if client_id
                else DefaultAzureCredential()
            )
            client = CosmosClient(endpoint, credential=credential)
            database = client.get_database_client(
                os.getenv(ENV_AZURE_COSMOS_DATABASE, DEFAULT_COSMOS_DATABASE)
            )
            return database.get_container_client("plans")
        except Exception:  # noqa: BLE001
            return None

    def save(self, response: ConversationResponse) -> str:
        plan_id = str(uuid4())
        document = {
            "id": plan_id,
            "planId": plan_id,
            "ttl": environment_int(ENV_PLAN_TTL_SECONDS, DEFAULT_PLAN_TTL_SECONDS),
            **response.model_dump(mode="json"),
        }
        if self._container is None:
            self._memory[plan_id] = document
        else:
            try:
                self._container.upsert_item(document)  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001
                self._memory[plan_id] = document
        return plan_id