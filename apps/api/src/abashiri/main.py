import os
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from abashiri.api.routes.conversations import router as conversations_router
from abashiri.config import (
    DEFAULT_CORS_ORIGINS,
    DEFAULT_MAX_REQUEST_BYTES,
    ENV_API_CORS_ORIGINS,
    ENV_MAX_REQUEST_BYTES,
    environment_int,
)
from abashiri.observability import configure_telemetry, correlation_id, log_event

app = FastAPI(title="Abashiri Concierge API", version="0.1.0")
configure_telemetry()
cors_origins = [
    origin.strip()
    for origin in os.getenv(ENV_API_CORS_ORIGINS, DEFAULT_CORS_ORIGINS).split(",")
    if origin.strip()
]
for origin in cors_origins:
    parsed_origin = urlparse(origin)
    if parsed_origin.scheme not in {"http", "https"} or not parsed_origin.netloc:
        raise RuntimeError(f"Invalid CORS origin: {origin}")
    if origin == "*":
        raise RuntimeError("Wildcard CORS origins are not allowed")

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(conversations_router)


@app.middleware("http")
async def log_request(request: Request, call_next: object) -> Response:
    request_id = correlation_id()
    max_request_bytes = environment_int(ENV_MAX_REQUEST_BYTES, DEFAULT_MAX_REQUEST_BYTES)
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > max_request_bytes:
        response = JSONResponse(status_code=413, content={"detail": "Request body is too large"})
        response.headers["x-request-id"] = request_id
        return response
    response = await call_next(request)  # type: ignore[operator]
    response.headers["x-request-id"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    log_event("http_request", request_id=request_id, detail=f"{request.method} {request.url.path}")
    return response


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
async def readyz() -> dict[str, str]:
    return {"status": "ready"}
