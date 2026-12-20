import logging

import httpx2
import pytest

from automati.logic.telegram.client import (
    MAX_MESSAGE_LENGTH,
    TelegramClient,
    TelegramError,
    build_http_client,
)

BASE_URL = "https://api.telegram.org/bot123:secret"


def _client(handler) -> TelegramClient:
    http = httpx2.AsyncClient(base_url=BASE_URL, transport=httpx2.MockTransport(handler))
    return TelegramClient(http, chat_id="42")


async def test_send_message_posts_the_text_to_the_configured_chat():
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append((str(request.url), request.read()))
        return httpx2.Response(200, json={"ok": True, "result": {"message_id": 7}})

    assert await _client(handler).send_message("hola") == 7
    url, body = seen[0]
    assert url == f"{BASE_URL}/sendMessage"
    assert b'"chat_id":"42"' in body
    assert b'"text":"hola"' in body


async def test_rejected_message_raises_with_the_status_and_logs_the_truncated_body(caplog):
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(400, text="Bad Request: chat not found " + "x" * 1000)

    with caplog.at_level(logging.WARNING), pytest.raises(TelegramError) as exc_info:
        await _client(handler).send_message("hola")

    assert str(exc_info.value) == "HTTP 400"
    [record] = caplog.records
    assert record.status == 400
    assert record.body.startswith("Bad Request: chat not found")
    assert len(record.body) == 200


async def test_network_error_does_not_leak_the_token():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(f"fallo {request.url}")

    with pytest.raises(TelegramError) as exc_info:
        await _client(handler).send_message("hola")

    assert str(exc_info.value) == "ConnectError"


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, json={"ok": True}),
        httpx2.Response(200, json={"ok": True, "result": None}),
        httpx2.Response(200, text="not json"),
    ],
)
async def test_unexpected_success_body_is_a_telegram_error(response):
    with pytest.raises(TelegramError, match="respuesta inesperada"):
        await _client(lambda request: response).send_message("hola")


def test_http_client_targets_the_bot_api_with_the_token():
    http = build_http_client("123:secret")

    assert str(http.base_url).rstrip("/") == BASE_URL
    assert http.timeout.read == 15.0


def test_message_limit_is_the_telegram_one():
    assert MAX_MESSAGE_LENGTH == 4096
