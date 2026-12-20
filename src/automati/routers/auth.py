import logging
import secrets

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

API_KEY_HEADER = "X-API-Key"
OPEN_PATHS = {"/health"}
UNAUTHORIZED_DETAIL = "Invalid or missing API key"

api_key_header = APIKeyHeader(name=API_KEY_HEADER, auto_error=False)


def is_valid_key(key: str | None, expected: str) -> bool:
    return key is not None and secrets.compare_digest(key.encode(), expected.encode())


def require_api_key(request: Request, key: str | None = Depends(api_key_header)) -> None:
    if not is_valid_key(key, request.app.state.api_key):
        raise HTTPException(status_code=401, detail=UNAUTHORIZED_DETAIL)


class ApiKeyMiddleware:
    """Rejects requests without the key before the body is read: otherwise anyone on the LAN
    could make the service buffer an arbitrarily large body just to answer 401."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in OPEN_PATHS:
            await self._app(scope, receive, send)
            return

        headers = {name.decode().lower(): value.decode() for name, value in scope["headers"]}
        if not is_valid_key(headers.get(API_KEY_HEADER.lower()), scope["app"].state.api_key):
            client = scope.get("client")
            logger.warning(
                "Rejected request without a valid API key",
                extra={"path": scope["path"], "client": client[0] if client else None},
            )
            response = JSONResponse(status_code=401, content={"detail": UNAUTHORIZED_DETAIL})
            await response(scope, receive, send)
            return

        await self._app(scope, receive, send)
