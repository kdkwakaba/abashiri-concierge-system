import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from abashiri.api.routes.conversations import router as conversations_router
from abashiri.config import DEFAULT_CORS_ORIGINS, ENV_API_CORS_ORIGINS
from abashiri.observability import configure_telemetry, correlation_id, log_event

app = FastAPI(title="Abashiri Concierge API", version="0.1.0")
configure_telemetry()
cors_origins = [
    origin.strip()
    for origin in os.getenv(ENV_API_CORS_ORIGINS, DEFAULT_CORS_ORIGINS).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(conversations_router)


@app.middleware("http")
async def log_request(request: Request, call_next: object) -> Response:
    request_id = request.headers.get("x-request-id", correlation_id())
    response = await call_next(request)  # type: ignore[operator]
    response.headers["x-request-id"] = request_id
    log_event("http_request", request_id=request_id, detail=f"{request.method} {request.url.path}")
    return response


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
async def readyz() -> dict[str, str]:
    return {"status": "ready"}
