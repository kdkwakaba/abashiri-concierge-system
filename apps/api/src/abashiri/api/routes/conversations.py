from abashiri.agents.concierge import FoundryConnectionError
from abashiri.api.input_safety import (
    PromptSafetyError,
    validate_replan_prompt,
    validate_trip_prompt,
)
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
async def replan_conversation(request: ReplanRequest) -> ReplanResponse:
    try:
        validate_replan_prompt(request.update_message)
        return service.replan(request)
    except PromptSafetyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/stream")
async def stream_conversation(request: ConversationRequest) -> StreamingResponse:
    try:
        if request.message:
            validate_trip_prompt(request.message)
        response = service.create_plan(request)
    except PromptSafetyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except FoundryConnectionError as error:
        raise HTTPException(
            status_code=502,
            detail="Foundry condition extraction is unavailable",
        ) from error
    return StreamingResponse(event_stream(response), media_type="text/event-stream")