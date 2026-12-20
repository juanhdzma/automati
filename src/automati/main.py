import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel

from .config import load_allowed_hosts, load_settings
from .logging_config import setup_logging
from .logic.smart_home.client import TuyaClient
from .logic.smart_home.errors import DeviceUnavailable, InvalidDesiredState
from .logic.smart_home.schedule import runner
from .logic.smart_home.store import TimerStore
from .logic.smart_home.tv import TvRemote
from .logic.telegram.client import TelegramClient, TelegramError, build_http_client
from .routers import smart_home, telegram
from .routers.auth import ApiKeyMiddleware

MAX_BODY_BYTES = 64 * 1024

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    setup_logging([settings.telegram_bot_token])
    store = TimerStore(settings.db_path)
    try:
        async with build_http_client(settings.telegram_bot_token) as telegram_http:
            client = TuyaClient(settings.tuya_keys)
            app.state.api_key = settings.api_key
            app.state.trusted_clients = settings.trusted_clients
            app.state.trusted_proxies = settings.trusted_proxies
            app.state.device_client = client
            app.state.timer_store = store
            app.state.tv_remote = TvRemote(
                settings.tv.host, settings.tv.certfile, settings.tv.keyfile
            )
            app.state.telegram_client = TelegramClient(telegram_http, settings.telegram_chat_id)

            scheduler = asyncio.create_task(runner(client, store), name="scheduler")
            app.state.scheduler = scheduler
            try:
                yield
            finally:
                scheduler.cancel()
                # Wait for the cancellation so no job is left half done while the store closes.
                await asyncio.gather(scheduler, return_exceptions=True)
    finally:
        store.close()


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    detail = "; ".join(
        f"{'.'.join(str(part) for part in error['loc'][1:]) or 'body'}: {error['msg']}"
        for error in exc.errors()
    )
    return JSONResponse(status_code=422, content={"detail": detail})


async def invalid_desired_state(request: Request, exc: InvalidDesiredState) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error", extra={"path": request.url.path})
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


async def device_unavailable(request: Request, exc: DeviceUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


async def telegram_error(request: Request, exc: TelegramError) -> JSONResponse:
    return JSONResponse(
        status_code=502, content={"detail": f"Telegram did not respond: {exc}"}
    )


class HealthResponse(BaseModel):
    status: Literal["ok"]


async def health(request: Request):
    """Container healthcheck. It never touches devices on purpose."""
    if request.app.state.scheduler.done():
        return JSONResponse(status_code=503, content={"detail": "Scheduler is not running"})
    return HealthResponse(status="ok")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Automati",
        description="Personal automations. LAN only; every endpoint except /health needs X-API-Key.",
        lifespan=lifespan,
        max_body_size=MAX_BODY_BYTES,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(ApiKeyMiddleware)
    allowed_hosts = load_allowed_hosts()
    if allowed_hosts:
        # Added last so it runs first: a DNS-rebinding Host is refused before auth looks at it.
        app.add_middleware(
            TrustedHostMiddleware, allowed_hosts=[*allowed_hosts, "localhost", "127.0.0.1"]
        )
    app.include_router(smart_home.router)
    app.include_router(telegram.router)
    app.add_api_route("/health", health, methods=["GET"], response_model=HealthResponse)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(InvalidDesiredState, invalid_desired_state)
    app.add_exception_handler(Exception, unexpected_error)
    app.add_exception_handler(DeviceUnavailable, device_unavailable)
    app.add_exception_handler(TelegramError, telegram_error)
    return app


app = create_app()
