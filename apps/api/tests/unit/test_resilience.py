import pytest
from abashiri.observability import mask_pii
from abashiri.resilience import CircuitBreaker, CircuitOpenError, retry


def test_retry_recovers_from_a_transient_provider_failure() -> None:
    attempts = 0

    def operation() -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("temporary")
        return "ok"

    assert retry(operation, base_delay_seconds=0) == "ok"
    assert attempts == 2


def test_circuit_opens_after_repeated_failures() -> None:
    breaker = CircuitBreaker(failure_threshold=2)
    with pytest.raises(OSError):
        breaker.call(lambda: (_ for _ in ()).throw(OSError("down")))
    with pytest.raises(OSError):
        breaker.call(lambda: (_ for _ in ()).throw(OSError("down")))
    with pytest.raises(CircuitOpenError):
        breaker.call(lambda: "unreachable")


def test_mask_pii_removes_email_and_phone() -> None:
    assert "test@example.com" not in mask_pii("test@example.com 090-1234-5678")
    assert "090-1234-5678" not in mask_pii("test@example.com 090-1234-5678")


def test_mask_pii_removes_bearer_and_token_values() -> None:
    masked = mask_pii("Authorization: Bearer abc123 api_key=secret-value")

    assert "abc123" not in masked
    assert "secret-value" not in masked