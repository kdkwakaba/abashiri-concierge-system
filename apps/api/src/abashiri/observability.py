import logging
import os
import re
from uuid import uuid4

_LOGGER = logging.getLogger("abashiri")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?:\+?81[- ]?)?0\d{1,4}[- ]?\d{1,4}[- ]?\d{3,4}")
_SECRET = re.compile(
    r"(?i)(authorization\s*:\s*bearer\s+|(?:api[_-]?key|access[_-]?token|secret)\s*[=:]\s*)[^\s,;]+"
)


def configure_telemetry() -> None:
    connection_string = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not connection_string:
        return
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor

        configure_azure_monitor(connection_string=connection_string)
    except ImportError:
        _LOGGER.warning("Azure Monitor exporter is not installed; telemetry is disabled")


def correlation_id() -> str:
    return uuid4().hex


def mask_pii(value: str) -> str:
    masked = _PHONE.sub("[phone]", _EMAIL.sub("[email]", value))
    return _SECRET.sub(r"\1[secret]", masked)


def log_event(event: str, *, request_id: str, detail: str = "") -> None:
    _LOGGER.info("event=%s request_id=%s detail=%s", event, request_id, mask_pii(detail))