import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .config import load_settings
from .logic.smart_home.client import TuyaClient
from .logic.smart_home.errors import DeviceUnavailable, InvalidDesiredState
from .logic.smart_home.schedule import runner
from .logic.smart_home.store import TimerStore
from .logic.smart_home.tv import TvRemote
from .logic.telegram.client import TelegramClient, TelegramError, build_http_client
from .routers import smart_home, telegram
from .routers.auth import ApiKeyMiddleware

logger = logging.getLogger(__name__)
_STANDARD_RECORD_FIELDS = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="seconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        payload.update(
            {k: v for k, v in record.__dict__.items() if k not in _STANDARD_RECORD_FIELDS}
        )
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


_handler = logging.StreamHandler()
_handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[_handler])
# httpx2 logs every URL at INFO and the Telegram one carries the bot token.
logging.getLogger("httpx2").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    store = TimerStore(settings.db_path)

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
        app.state.telegram_client = TelegramClient(
            telegram_http, settings.telegram_chat_id
        )

        scheduler = asyncio.create_task(runner(client, store), name="scheduler")
        try:
            yield
        finally:
            scheduler.cancel()
            # Wait for the cancellation so no job is left half done while the store closes.
            await asyncio.gather(scheduler, return_exceptions=True)
            store.close()


app = FastAPI(
    title="Automati",
    description="Personal automations. LAN only; every endpoint except /health needs X-API-Key.",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(ApiKeyMiddleware)
app.include_router(smart_home.router)
app.include_router(telegram.router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    detail = "; ".join(
        f"{'.'.join(str(part) for part in error['loc'][1:]) or 'body'}: {error['msg']}"
        for error in exc.errors()
    )
    return JSONResponse(status_code=422, content={"detail": detail})


@app.exception_handler(InvalidDesiredState)
async def invalid_desired_state(request: Request, exc: InvalidDesiredState) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error", extra={"path": request.url.path})
    return JSONResponse(status_code=500, content={"detail": "Internal error"})


@app.exception_handler(DeviceUnavailable)
async def device_unavailable(request: Request, exc: DeviceUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(TelegramError)
async def telegram_error(request: Request, exc: TelegramError) -> JSONResponse:
    return JSONResponse(
        status_code=502, content={"detail": f"Telegram did not respond: {exc}"}
    )


class HealthResponse(BaseModel):
    status: Literal["ok"]


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Container healthcheck. It never touches devices on purpose."""
    return HealthResponse(status="ok")
