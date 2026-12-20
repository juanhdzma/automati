import asyncio
import json
import logging
import sqlite3

import pytest

from automati.logic.smart_home.devices import DEVICES
from automati.main import JsonFormatter, app, lifespan


def test_health_answers_ok_without_touching_devices(client):
    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_lifespan_wires_every_client_from_the_settings(client, tmp_path):
    state = client.app.state

    assert state.telegram_client._chat_id == "42"
    assert state.tv_remote._host == "192.0.2.10"
    assert state.tv_remote._certfile == str(tmp_path / "tv-cert.pem")
    assert state.device_client._keys[DEVICES["fan"].dev_id] == "fake-fan-key"
    assert state.device_client._keys[DEVICES["curtain"].dev_id] == "fake-curtain-key"
    assert (tmp_path / "timers.db").exists()


async def test_shutdown_cancels_the_scheduler_and_closes_the_store(env):
    async with asyncio.timeout(5):
        async with lifespan(app):
            scheduler = next(t for t in asyncio.all_tasks() if t.get_name() == "scheduler")
            store = app.state.timer_store

    assert scheduler.done()
    with pytest.raises(sqlite3.ProgrammingError):
        store.pending()


def test_log_records_keep_their_extra_fields():
    record = logging.getLogger("t").makeRecord(
        "t", logging.INFO, "f.py", 1, "aplicado %s", ("ok",), None,
        extra={"timer_id": "abc123"},
    )

    payload = json.loads(JsonFormatter().format(record))

    assert payload["message"] == "aplicado ok"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "t"
    assert payload["timer_id"] == "abc123"


def test_log_records_keep_the_traceback():
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = logging.getLogger("t").makeRecord(
            "t", logging.ERROR, "f.py", 1, "fallo", (), sys.exc_info()
        )

    assert "ValueError: boom" in json.loads(JsonFormatter().format(record))["exc_info"]


def test_httpx2_does_not_log_the_telegram_url():
    assert logging.getLogger("httpx2").level == logging.WARNING


def test_openapi_documents_responses_and_errors(client):
    paths = client.get("/openapi.json").json()["paths"]
    schemas = client.get("/openapi.json").json()["components"]["schemas"]

    assert {"200", "422", "503"} <= set(paths["/smart-home/toggle"]["post"]["responses"])
    assert {"200", "422", "503"} <= set(paths["/smart-home/timer"]["post"]["responses"])
    assert {"200", "422", "502"} <= set(paths["/telegram/message"]["post"]["responses"])
    assert schemas["State"]["enum"] == ["on", "off", "open", "closed"]
    assert set(schemas["ToggleResponse"]["properties"]) == {
        "item", "label", "previous_state", "state"
    }
    assert set(schemas["TimerResponse"]["properties"]) == {
        "item", "label", "state", "off_in_seconds"
    }
    assert set(schemas["MessageResponse"]["properties"]) == {"message_id"}
