from collections.abc import Callable
from time import monotonic, sleep
from typing import TypeVar

Result = TypeVar("Result")


class CircuitOpenError(RuntimeError):
    pass


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, reset_after_seconds: float = 30) -> None:
        self._failure_threshold = failure_threshold
        self._reset_after_seconds = reset_after_seconds
        self._failures = 0
        self._opened_at: float | None = None

    def call(self, operation: Callable[[], Result]) -> Result:
        if self._opened_at is not None:
            if monotonic() - self._opened_at < self._reset_after_seconds:
                raise CircuitOpenError("external provider circuit is open")
            self._opened_at = None
            self._failures = 0
        try:
            result = operation()
        except OSError:
            self._failures += 1
            if self._failures >= self._failure_threshold:
                self._opened_at = monotonic()
            raise
        self._failures = 0
        return result


def retry(
    operation: Callable[[], Result], attempts: int = 3, base_delay_seconds: float = 0.05
) -> Result:
    for attempt in range(attempts):
        try:
            return operation()
        except OSError:
            if attempt == attempts - 1:
                raise
            sleep(base_delay_seconds * (2**attempt))
    raise RuntimeError("unreachable")