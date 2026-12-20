import ipaddress
import logging
import secrets

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

API_KEY_HEADER = "x-api-key"
CLIENT_HEADER = "x-client"
CLIENT_HEADER_VALUE = "widget"
REAL_IP_HEADER = "x-real-ip"
OPEN_PATHS = {"/health"}
TRUSTED_CLIENT_PREFIX = "/smart-home/"
UNAUTHORIZED_DETAIL = "Invalid or missing API key"

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _headers(scope: Scope) -> dict[str, str]:
    return {name.decode().lower(): value.decode() for name, value in scope["headers"]}


def is_valid_key(key: str | None, expected: str) -> bool:
    return key is not None and secrets.compare_digest(key.encode(), expected.encode())


def _contains(networks, ip) -> bool:
    return any(ip in network for network in networks)


def client_ip(scope: Scope, headers: dict[str, str]):
    """The peer address, or the one a trusted proxy reports in X-Real-IP (set by Nginx Proxy
    Manager from the TCP peer, never copied from the request)."""
    peer = scope.get("client")
    if not peer:
        return None
    try:
        ip = ipaddress.ip_address(peer[0])
        if _contains(scope["app"].state.trusted_proxies, ip) and REAL_IP_HEADER in headers:
            ip = ipaddress.ip_address(headers[REAL_IP_HEADER])
    except ValueError:
        return None
    return ip


def is_trusted_client(scope: Scope, headers: dict[str, str]) -> bool:
    """Smart-home calls from an allowlisted address that send the fixed X-Client header, which
    is not a secret: it only forces a browser to preflight, so a web page open on that device
    cannot fire requests."""
    if not scope["path"].startswith(TRUSTED_CLIENT_PREFIX):
        return False
    if headers.get(CLIENT_HEADER) != CLIENT_HEADER_VALUE:
        return False
    ip = client_ip(scope, headers)
    return ip is not None and _contains(scope["app"].state.trusted_clients, ip)


def is_authorized(scope: Scope) -> bool:
    headers = _headers(scope)
    return is_valid_key(headers.get(API_KEY_HEADER), scope["app"].state.api_key) or (
        is_trusted_client(scope, headers)
    )


def require_api_key(request: Request, key: str | None = Depends(api_key_header)) -> None:
    if not is_authorized(request.scope):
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

        if not is_authorized(scope):
            peer = scope.get("client")
            logger.warning(
                "Rejected request without a valid API key",
                extra={"path": scope["path"], "client": peer[0] if peer else None},
            )
            response = JSONResponse(status_code=401, content={"detail": UNAUTHORIZED_DETAIL})
            await response(scope, receive, send)
            return

        await self._app(scope, receive, send)
