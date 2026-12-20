import asyncio
import io
import json
import logging
import sqlite3
from types import SimpleNamespace

import pytest

from fastapi.testclient import TestClient

from automati.logic.smart_home.devices import DEVICES
from automati import main
from automati.logging_config import JsonFormatter, SecretFilter, setup_logging
from automati.main import app, lifespan
from automati.routers.smart_home import get_device_client, get_tv_remote
from fakes import API_KEY, TV_HOST


def _fail_on_use():
    raise AssertionError("/health touched a device")


def test_health_answers_ok_without_touching_devices(client):
    app.dependency_overrides[get_device_client] = _fail_on_use
    app.dependency_overrides[get_tv_remote] = _fail_on_use

    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_health_is_503_when_the_scheduler_task_died(client, monkeypatch):
    monkeypatch.setattr(client.app.state, "scheduler", SimpleNamespace(done=lambda: True))

    resp = client.get("/health")

    assert resp.status_code == 503
    assert resp.json() == {"detail": "Scheduler is not running"}


def test_health_is_503_after_a_real_scheduler_task_finishes(env):
    async def finished_scheduler():
        task = asyncio.create_task(asyncio.sleep(0))
        await task
        return task

    with TestClient(app) as c:
        c.app.state.scheduler = asyncio.run(finished_scheduler())
        assert c.get("/health").status_code == 503


def test_lifespan_wires_every_client_from_the_settings(client, tmp_path):
    state = client.app.state

    assert state.telegram_client._chat_id == "42"
    assert state.tv_remote._host == TV_HOST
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
        store.pending_count()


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


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_interactive_docs_are_not_served(client, path):
    assert client.get(path).status_code == 404


def test_validation_errors_join_every_error_in_one_detail_string(client):
    resp = client.post("/smart-home/timer")

    assert resp.status_code == 422
    assert resp.json() == {"detail": "item: Field required; seconds: Field required"}


def test_validation_errors_use_a_single_detail_string_without_echoing_the_input(client):
    resp = client.post("/telegram/message", json={"text": "x" * 5000})

    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("text: ")
    assert "xxxx" not in resp.text

    resp = client.post("/smart-home/toggle", params={"item": "microwave"})

    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("item: ")


@pytest.fixture
def exploding_device_client():
    class Boom:
        def lock(self, device):
            raise RuntimeError("secret internals")

    app.dependency_overrides[get_device_client] = lambda: Boom()
    yield
    app.dependency_overrides.clear()


def test_unexpected_errors_are_json_and_hide_the_exception(env, exploding_device_client):
    with TestClient(app, headers={"X-API-Key": API_KEY}, raise_server_exceptions=False) as c:
        resp = c.post("/smart-home/toggle", params={"item": "fan"})

    assert resp.status_code == 500
    assert resp.json() == {"detail": "Internal error"}


async def test_the_store_is_closed_when_wiring_a_client_fails(env, monkeypatch):
    def broken_remote(*args):
        raise RuntimeError("cannot build the remote")

    monkeypatch.setattr(main, "TvRemote", broken_remote)

    with pytest.raises(RuntimeError, match="cannot build the remote"):
        async with lifespan(app):
            pass

    with pytest.raises(sqlite3.ProgrammingError):
        app.state.timer_store.pending_count()


TOKEN = "123:secret-token"


def _logged(secrets, log):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(SecretFilter(secrets))
    logger = logging.getLogger("secret-test")
    logger.propagate = False
    logger.addHandler(handler)
    try:
        log(logger)
    finally:
        logger.removeHandler(handler)
    return stream.getvalue()


def test_a_secret_in_the_message_is_redacted():
    out = _logged([TOKEN], lambda log: log.warning("calling https://x/bot%s/send", TOKEN))

    assert TOKEN not in out
    assert json.loads(out)["message"] == "calling https://x/bot***/send"


def test_a_secret_inside_an_exception_traceback_is_redacted():
    def log(logger):
        try:
            raise ValueError(f"failed https://api.telegram.org/bot{TOKEN}/sendMessage")
        except ValueError:
            logger.exception("boom")

    out = _logged([TOKEN], log)

    assert TOKEN not in out
    assert "bot***/sendMessage" in json.loads(out)["exc_info"]


def test_text_without_secrets_is_untouched():
    out = _logged([TOKEN], lambda log: log.info("plain %s", "text"))

    assert json.loads(out)["message"] == "plain text"


def test_an_empty_secret_does_not_redact_anything():
    out = _logged([""], lambda log: log.info("plain %s", "text"))

    assert json.loads(out)["message"] == "plain text"


async def test_the_lifespan_redacts_the_telegram_token_from_the_root_logs(env, capsys):
    async with lifespan(app):
        logging.getLogger("leak-test").warning("url https://x/bot123:test-token/send")

    assert "123:test-token" not in capsys.readouterr().err


def test_setup_logging_quiets_httpx2_and_does_not_stack_handlers():
    setup_logging([TOKEN])
    setup_logging([TOKEN])

    ours = [h for h in logging.getLogger().handlers if isinstance(h.formatter, JsonFormatter)]
    assert len(ours) == 1
    assert logging.getLogger("httpx2").level == logging.WARNING
