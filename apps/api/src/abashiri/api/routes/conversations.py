from abashiri.agents.concierge import FoundryConnectionError
from abashiri.api.sse import event_stream
from abashiri.domain.models import (
    ConversationRequest,
    ConversationResponse,
    ReplanRequest,
    ReplanResponse,
)
from abashiri.services.trip_service import TripService
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/api/conversations", tags=["conversations"])
service = TripService()


@router.post("", response_model=ConversationResponse)
async def create_conversation(request: ConversationRequest) -> ConversationResponse:
    try:
        return service.create_plan(request)
    except FoundryConnectionError as error:
        raise HTTPException(
            status_code=502,
            detail="Foundry condition extraction is unavailable",
        ) from error


@router.post("/replan", response_model=ReplanResponse)
async def replan_conversation(request: ReplanRequest) -> ReplanResponse:
    return service.replan(request)


@router.post("/stream")
async def stream_conversation(request: ConversationRequest) -> StreamingResponse:
    try:
        response = service.create_plan(request)
    except FoundryConnectionError as error:
        raise HTTPException(
            status_code=502,
            detail="Foundry condition extraction is unavailable",
        ) from error
    return StreamingResponse(event_stream(response), media_type="text/event-stream")