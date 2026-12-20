import asyncio
import json
import logging
import sqlite3
from datetime import UTC, datetime

import pytest

from fastapi.testclient import TestClient

from automati.logic.smart_home.devices import DEVICES
from automati.main import JsonFormatter, app, lifespan
from automati.routers.smart_home import get_device_client
from conftest import API_KEY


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
    assert payload["time"] == datetime.fromtimestamp(record.created, UTC).isoformat(
        timespec="seconds"
    )


def test_log_time_is_utc_iso8601():
    record = logging.getLogger("t").makeRecord("t", logging.INFO, "f.py", 1, "m", (), None)
    record.created = 0

    assert json.loads(JsonFormatter().format(record))["time"] == "1970-01-01T00:00:00+00:00"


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


def test_openapi_documents_responses_errors_and_the_api_key():
    spec = app.openapi()
    paths, schemas = spec["paths"], spec["components"]

    for path in ("/smart-home/toggle", "/smart-home/timer"):
        assert {"200", "401", "422", "503"} <= set(paths[path]["post"]["responses"])
    assert {"200", "401", "422", "502"} <= set(paths["/telegram/message"]["post"]["responses"])
    assert "security" not in paths["/health"]["get"]
    assert paths["/smart-home/toggle"]["post"]["security"] == [{"APIKeyHeader": []}]
    assert schemas["securitySchemes"]["APIKeyHeader"]["name"] == "X-API-Key"
    assert schemas["schemas"]["State"]["enum"] == ["on", "off", "open", "closed"]
    assert set(schemas["schemas"]["ToggleResponse"]["properties"]) == {
        "item", "label", "previous_state", "state"
    }
    assert set(schemas["schemas"]["TimerResponse"]["properties"]) == {
        "item", "label", "state", "off_in_seconds"
    }
    assert set(schemas["schemas"]["MessageResponse"]["properties"]) == {"message_id"}


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_interactive_docs_are_not_served(client, path):
    assert client.get(path).status_code == 404


def test_validation_errors_use_a_single_detail_string_without_echoing_the_input(client):
    resp = client.post("/telegram/message", json={"text": "x" * 5000})

    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("text: ")
    assert "xxxx" not in resp.text

    resp = client.post("/smart-home/toggle", params={"item": "microwave"})

    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("item: ")


def test_unexpected_errors_are_json_and_hide_the_exception(env):
    class Boom:
        def lock(self, device):
            raise RuntimeError("secret internals")

    app.dependency_overrides[get_device_client] = lambda: Boom()
    with TestClient(app, headers={"X-API-Key": API_KEY}, raise_server_exceptions=False) as c:
        resp = c.post("/smart-home/toggle", params={"item": "fan"})
    app.dependency_overrides.clear()

    assert resp.status_code == 500
    assert resp.json() == {"detail": "Internal error"}
