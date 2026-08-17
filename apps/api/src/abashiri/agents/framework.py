import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

from agent_framework.openai import OpenAIChatCompletionClient
from azure.identity import DefaultAzureCredential, ManagedIdentityCredential
from pydantic import BaseModel

from abashiri.config import (
    ENV_AZURE_CLIENT_ID,
    ENV_AZURE_FOUNDRY_ENDPOINT,
    ENV_AZURE_FOUNDRY_MODEL_DEPLOYMENT,
)

_Result = TypeVar("_Result", bound=BaseModel)


class AgentFrameworkRunner:
    @staticmethod
    def is_configured() -> bool:
        return bool(
            os.getenv(ENV_AZURE_FOUNDRY_ENDPOINT)
            and os.getenv(ENV_AZURE_FOUNDRY_MODEL_DEPLOYMENT)
        )

    @staticmethod
    def _credential() -> DefaultAzureCredential | ManagedIdentityCredential:
        client_id = os.getenv(ENV_AZURE_CLIENT_ID)
        return (
            ManagedIdentityCredential(client_id=client_id)
            if client_id
            else DefaultAzureCredential()
        )

    @staticmethod
    def _base_url() -> str:
        return os.environ[ENV_AZURE_FOUNDRY_ENDPOINT].rstrip("/").removesuffix("/responses")

    @classmethod
    def run_structured(
        cls,
        *,
        name: str,
        instructions: str,
        message: str,
        response_format: type[_Result],
    ) -> _Result:
        client = OpenAIChatCompletionClient(
            model=os.environ[ENV_AZURE_FOUNDRY_MODEL_DEPLOYMENT],
            base_url=cls._base_url(),
            credential=cls._credential(),
        )
        agent = client.as_agent(name=name, instructions=instructions)

        async def run() -> _Result:
            response = await agent.run(message, options={"response_format": response_format})
            if response.value is None:
                raise ValueError("Agent returned no structured output")
            if isinstance(response.value, response_format):
                return response.value
            return response_format.model_validate(response.value)

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(run())

        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(lambda: asyncio.run(run())).result()
