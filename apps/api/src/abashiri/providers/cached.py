from collections.abc import Callable
from time import monotonic
from typing import TypeVar

Result = TypeVar("Result")


class TtlCache:
    def __init__(self, ttl_seconds: float = 300) -> None:
        self._ttl_seconds = ttl_seconds
        self._entries: dict[str, tuple[float, object]] = {}

    def get_or_load(self, key: str, loader: Callable[[], Result]) -> Result:
        entry = self._entries.get(key)
        if entry is not None and monotonic() - entry[0] < self._ttl_seconds:
            return entry[1]  # type: ignore[return-value]
        value = loader()
        self._entries[key] = (monotonic(), value)
        return value