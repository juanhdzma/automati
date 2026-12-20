import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .config import load_settings
from .logic.smart_home.client import TuyaClient
from .logic.smart_home.errors import DeviceUnavailable
from .logic.smart_home.schedule import runner
from .logic.smart_home.store import TimerStore
from .logic.smart_home.tv import TvRemote
from .logic.telegram.client import TelegramClient, TelegramError, build_http_client
from .routers import smart_home, telegram

_STANDARD_RECORD_FIELDS = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "time": self.formatTime(record),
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
# httpx2 loguea cada URL en INFO y la de Telegram lleva el token del bot.
logging.getLogger("httpx2").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    store = TimerStore(settings.db_path)

    async with build_http_client(settings.telegram_bot_token) as telegram_http:
        client = TuyaClient(settings.tuya_keys)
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
            # Se espera la cancelacion para que no quede un job a medias con el store ya cerrandose.
            await asyncio.gather(scheduler, return_exceptions=True)
            store.close()


app = FastAPI(
    title="Automati",
    description="Automatizaciones personales. Solo LAN, sin auth.",
    lifespan=lifespan,
)

app.include_router(smart_home.router)
app.include_router(telegram.router)


@app.exception_handler(DeviceUnavailable)
async def device_unavailable(request: Request, exc: DeviceUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(TelegramError)
async def telegram_error(request: Request, exc: TelegramError) -> JSONResponse:
    return JSONResponse(
        status_code=502, content={"detail": f"Telegram no respondio: {exc}"}
    )


class HealthResponse(BaseModel):
    status: Literal["ok"]


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Healthcheck del container. No toca devices a proposito."""
    return HealthResponse(status="ok")
