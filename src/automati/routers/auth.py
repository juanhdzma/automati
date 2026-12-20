import ipaddress
import logging
import secrets

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

API_KEY_HEADER = b"x-api-key"
CLIENT_HEADER = b"x-client"
CLIENT_HEADER_VALUE = b"widget"
REAL_IP_HEADER = b"x-real-ip"
OPEN_PATHS = {"/health"}
TRUSTED_CLIENT_PREFIX = "/smart-home/"
UNAUTHORIZED_DETAIL = "Invalid or missing API key"

USED_HEADERS = {API_KEY_HEADER, CLIENT_HEADER, REAL_IP_HEADER}


def _headers(scope: Scope) -> dict[bytes, bytes]:
    """Only the headers auth needs, as raw bytes: decoding the rest would turn a header that is
    not UTF-8 into a 500 before the key is even checked."""
    return {
        name.lower(): value for name, value in scope["headers"] if name.lower() in USED_HEADERS
    }


def is_valid_key(key: bytes | None, expected: str) -> bool:
    return key is not None and secrets.compare_digest(key, expected.encode())


def _contains(networks, ip) -> bool:
    return any(ip in network for network in networks)


def client_ip(scope: Scope, headers: dict[bytes, bytes]):
    """The peer address, or the one a trusted proxy reports in X-Real-IP (set by Nginx Proxy
    Manager from the TCP peer, never copied from the request)."""
    peer = scope.get("client")
    if not peer:
        return None
    try:
        ip = ipaddress.ip_address(peer[0])
        if _contains(scope["app"].state.trusted_proxies, ip) and REAL_IP_HEADER in headers:
            ip = ipaddress.ip_address(headers[REAL_IP_HEADER].decode())
    except ValueError:
        return None
    return ip


def is_trusted_client(scope: Scope, headers: dict[bytes, bytes]) -> bool:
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
