from collections import defaultdict
from threading import Lock, Semaphore
from time import monotonic

from abashiri.agents.concierge import FoundryConnectionError
from abashiri.api.input_safety import (
    PromptSafetyError,
    validate_replan_prompt,
    validate_trip_prompt,
)
from abashiri.api.sse import event_stream
from abashiri.config import (
    DEFAULT_MAX_SSE_CONNECTIONS,
    DEFAULT_RATE_LIMIT_REQUESTS,
    DEFAULT_RATE_LIMIT_WINDOW_SECONDS,
    ENV_MAX_SSE_CONNECTIONS,
    ENV_RATE_LIMIT_REQUESTS,
    ENV_RATE_LIMIT_WINDOW_SECONDS,
    environment_int,
)
from abashiri.domain.models import (
    ConversationRequest,
    ConversationResponse,
    ReplanRequest,
    ReplanResponse,
)
from abashiri.services.trip_service import TripService
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/api/conversations", tags=["conversations"])
service = TripService()

_rate_limit_lock = Lock()
_rate_limit_windows: defaultdict[str, list[float]] = defaultdict(list)


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(request: Request) -> None:
    now = monotonic()
    window = environment_int(
        ENV_RATE_LIMIT_WINDOW_SECONDS, DEFAULT_RATE_LIMIT_WINDOW_SECONDS
    )
    limit = environment_int(ENV_RATE_LIMIT_REQUESTS, DEFAULT_RATE_LIMIT_REQUESTS)
    key = _client_key(request)
    with _rate_limit_lock:
        timestamps = [
            timestamp
            for timestamp in _rate_limit_windows[key]
            if now - timestamp < window
        ]
        if len(timestamps) >= limit:
            _rate_limit_windows[key] = timestamps
            raise HTTPException(
                status_code=429,
                detail="Too many requests",
                headers={"Retry-After": str(window)},
            )
        timestamps.append(now)
        _rate_limit_windows[key] = timestamps


_sse_slots = Semaphore(
    environment_int(ENV_MAX_SSE_CONNECTIONS, DEFAULT_MAX_SSE_CONNECTIONS)
)


@router.post("", response_model=ConversationResponse)
async def create_conversation(
    http_request: Request, request: ConversationRequest
) -> ConversationResponse:
    _enforce_rate_limit(http_request)
    try:
        if request.message:
            validate_trip_prompt(request.message)
        return service.create_plan(request)
    except PromptSafetyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except FoundryConnectionError as error:
        raise HTTPException(
            status_code=502,
            detail="Foundry condition extraction is unavailable",
        ) from error


@router.post("/replan", response_model=ReplanResponse)
async def replan_conversation(http_request: Request, request: ReplanRequest) -> ReplanResponse:
    _enforce_rate_limit(http_request)
    try:
        validate_replan_prompt(request.update_message)
        return service.replan(request)
    except PromptSafetyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/stream")
async def stream_conversation(
    http_request: Request, request: ConversationRequest
) -> StreamingResponse:
    _enforce_rate_limit(http_request)
    if not _sse_slots.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="Conversation capacity is temporarily full")
    try:
        if request.message:
            validate_trip_prompt(request.message)
        response = service.create_plan(request)
    except PromptSafetyError as error:
        _sse_slots.release()
        raise HTTPException(status_code=422, detail=str(error)) from error
    except FoundryConnectionError as error:
        _sse_slots.release()
        raise HTTPException(
            status_code=502,
            detail="Foundry condition extraction is unavailable",
        ) from error
    async def guarded_stream():
        try:
            for event in event_stream(response):
                yield event
        finally:
            _sse_slots.release()

    return StreamingResponse(
        guarded_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )