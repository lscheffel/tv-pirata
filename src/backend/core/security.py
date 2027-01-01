"""API exposure guard: optional shared token, origin check and CORS allowlist.

Security model (P0 fix, deep review 2027-01-01):

- The API is a personal, single-user service. There is no user account system;
  the credential is one shared token from ``TV_PIRATA_API_TOKEN``.
- When the token is set, every ``/api/*`` route except ``/api/health`` and the
  API docs (``/docs``, ``/redoc``, ``/openapi.json``) require it, sent as
  ``Authorization: Bearer <token>`` or ``X-API-Token: <token>``.
- When the token is not set the API stays open for loopback-only use, but a
  startup warning is logged. Exposing the service beyond loopback without a
  token is an explicit operator decision, never the silent default.
- Regardless of the token, mutating requests carrying a cross-origin
  ``Origin`` header outside the allowlist are rejected. This closes the
  drive-by path where any website open in the owner's browser drives the
  local API (simple requests bypass CORS preflight, so CORS alone is not
  enough).
- CORS origins come from ``CORS_ORIGINS`` (comma-separated or JSON list).
  The default allowlist is loopback only and credentials are never allowed:
  the frontend authenticates with a bearer token, not cookies.
"""

from __future__ import annotations

import json
import logging
import os
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

TOKEN_ENV_VAR = "TV_PIRATA_API_TOKEN"
CORS_ENV_VAR = "CORS_ORIGINS"

DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://127.0.0.1:8005",
    "http://localhost:8005",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
PUBLIC_PATHS = frozenset({"/api/health"})
DOCS_PATHS = frozenset({"/docs", "/redoc", "/openapi.json"})


def parse_cors_origins(raw: str | None = None) -> list[str]:
    """Parse ``CORS_ORIGINS`` as a JSON list or comma-separated origins."""
    if raw is None:
        raw = os.getenv(CORS_ENV_VAR, "")
    raw = raw.strip()
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    origins: list[str] = []
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = []
        if isinstance(parsed, list):
            origins = [str(item).strip() for item in parsed]
    if not origins:
        origins = [part.strip() for part in raw.split(",")]
    origins = [origin.rstrip("/") for origin in origins if origin]
    return origins or list(DEFAULT_CORS_ORIGINS)


def configured_token() -> str:
    """Return the shared API token, or empty string when auth is disabled."""
    return os.getenv(TOKEN_ENV_VAR, "").strip()


def _request_token(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return request.headers.get("x-api-token", "").strip()


def _is_protected(path: str) -> bool:
    if path in PUBLIC_PATHS:
        return False
    return path.startswith("/api/") or path in DOCS_PATHS


class ApiSecurityMiddleware(BaseHTTPMiddleware):
    """Reject cross-origin mutations and, when configured, unauthenticated API use."""

    async def dispatch(self, request: Request, call_next):
        if request.method in MUTATING_METHODS:
            origin = request.headers.get("origin")
            if origin:
                allowed = parse_cors_origins()
                if "*" not in allowed and origin.rstrip("/") not in allowed:
                    return JSONResponse(
                        {"detail": "Cross-origin request rejected"},
                        status_code=403,
                    )

        token = configured_token()
        if token and _is_protected(request.url.path):
            presented = _request_token(request)
            if not presented or not secrets.compare_digest(presented, token):
                return JSONResponse(
                    {"detail": "Missing or invalid API token"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )

        return await call_next(request)


def log_security_posture() -> None:
    """Make the exposure posture explicit in the startup log."""
    origins = parse_cors_origins()
    if "*" in origins:
        logger.warning(
            "CORS_ORIGINS contains '*': any website can call this API from a browser. "
            "Restrict it to the origins you actually use."
        )
    if configured_token():
        logger.info("API token authentication enabled (%s is set).", TOKEN_ENV_VAR)
    else:
        logger.warning(
            "%s is not set: the API is unauthenticated. Keep the bind on loopback "
            "or set a token before exposing it to the LAN.",
            TOKEN_ENV_VAR,
        )
