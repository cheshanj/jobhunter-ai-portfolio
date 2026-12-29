"""
api/main.py - FastAPI application entry point.

Run with:
    uvicorn api.main:app --reload --port 8000

Docs at: http://localhost:8000/docs
"""
import re
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.auth import enforce_cookie_origin, user_id_from_request
from api.body_limits import ResumeUploadBodyLimitMiddleware
from api.errors import (
    error_response,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from api.routers import applications, auth, cover_letters, jobs, resume, scam, settings
from config import get_settings, settings as app_settings
from db.database import init_db

API_V1_PREFIX = "/api/v1"
API_LEGACY_PREFIX = "/api"

# ── LLM rate limiter ──────────────────────────────────────────────────────────
# Routes that call Claude (Haiku or Sonnet) are capped to prevent runaway spend.
_LLM_RATE_LIMIT   = app_settings.api_llm_rate_limit
_LLM_RATE_WINDOW  = app_settings.api_llm_rate_window_seconds

# POST paths that invoke Claude (Haiku or Sonnet).
# Matched as prefixes; middleware already gates on method=POST.
_LLM_PREFIXES = (
    f"{API_V1_PREFIX}/scam/score-all",
    f"{API_V1_PREFIX}/resume/tailor/",
    f"{API_V1_PREFIX}/cover-letters/generate/",
    f"{API_LEGACY_PREFIX}/scam/score-all",
    f"{API_LEGACY_PREFIX}/resume/tailor/",
    f"{API_LEGACY_PREFIX}/cover-letters/generate/",
)

_llm_request_times: dict[str, deque] = {}


def _check_llm_rate_limit(key: str) -> bool:
    """Return True if the request is within the rate limit, False if over."""
    now = time.monotonic()
    cutoff = now - _LLM_RATE_WINDOW
    bucket = _llm_request_times.setdefault(key, deque())
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= _LLM_RATE_LIMIT:
        return False
    bucket.append(now)
    return True


def _is_llm_request(path: str) -> bool:
    """Return True only for POST routes that can call an LLM."""
    if any(path.startswith(prefix) for prefix in _LLM_PREFIXES):
        return True
    return bool(re.match(r"^/api/(?:v1/)?scam/\d+/score$", path))


def _cors_origins() -> list[str]:
    """Return configured CORS origins, defaulting to the local Vite dev origin."""
    return [item.strip() for item in get_settings().cors_allow_origins.split(",") if item.strip()]


def mount_frontend(spa_app: FastAPI, dist_dir: Path | None = None) -> None:
    """Serve the built React app when frontend/dist is available."""
    dist_path = dist_dir or Path(__file__).resolve().parent.parent / "frontend" / "dist"
    index_path = dist_path / "index.html"
    if not index_path.exists():
        return

    assets_path = dist_path / "assets"
    if assets_path.exists():
        spa_app.mount(
            "/assets",
            StaticFiles(directory=str(assets_path)),
            name="frontend-assets",
        )

    @spa_app.get("/", include_in_schema=False)
    @spa_app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str = ""):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        requested_path = (dist_path / full_path).resolve()
        try:
            requested_path.relative_to(dist_path.resolve())
        except ValueError:
            return FileResponse(index_path)

        if full_path and requested_path.is_file():
            return FileResponse(requested_path)
        return FileResponse(index_path)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Ensure the SQLite schema exists when a container starts."""
    init_db()
    yield


app = FastAPI(
    title="JobHunter AI",
    description="Job discovery, scam detection, and resume tailoring API.",
    version="0.62.0",
    lifespan=lifespan,
    dependencies=[Depends(enforce_cookie_origin)],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    ResumeUploadBodyLimitMiddleware,
    max_upload_bytes=app_settings.resume_max_upload_bytes,
)

app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

_ROUTERS = (
    auth.router,
    jobs.router,
    scam.router,
    resume.router,
    applications.router,
    settings.router,
    cover_letters.router,
)

for router in _ROUTERS:
    app.include_router(router, prefix=API_V1_PREFIX)
    app.include_router(router, prefix=API_LEGACY_PREFIX, include_in_schema=False)


@app.middleware("http")
async def llm_rate_limit_middleware(request: Request, call_next):
    """Reject LLM-backed requests that exceed the per-window cap."""
    path = request.url.path
    if request.method == "POST" and _is_llm_request(path):
        user_id = user_id_from_request(request)
        key = f"user:{user_id}" if user_id is not None else f"ip:{request.client.host if request.client else 'unknown'}"
        if not _check_llm_rate_limit(key):
            return error_response(
                429,
                "rate_limited",
                f"Rate limit exceeded — max {_LLM_RATE_LIMIT} LLM requests per {_LLM_RATE_WINDOW}s.",
            )
    return await call_next(request)


@app.get(f"{API_V1_PREFIX}/health")
@app.get(f"{API_LEGACY_PREFIX}/health", include_in_schema=False)
def health():
    """Liveness check."""
    return {"status": "ok", "api_version": "v1"}


mount_frontend(app)
