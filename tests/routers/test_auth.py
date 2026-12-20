import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from automati.main import app
from automati.routers import smart_home
from automati.routers.auth import ApiKeyMiddleware
from fastapi import FastAPI
from conftest import API_KEY

PROTECTED = [
    ("/smart-home/toggle", {"item": "fan"}, None),
    ("/smart-home/timer", {"item": "fan", "seconds": 60}, None),
    ("/telegram/message", None, {"text": "hola"}),
]


@pytest.mark.parametrize(("path", "params", "body"), PROTECTED)
@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}, {"X-API-Key": ""}])
def test_requests_without_a_valid_key_are_rejected(env, path, params, body, headers):
    with TestClient(app) as anonymous:
        resp = anonymous.post(path, params=params, json=body, headers=headers)

    assert resp.status_code == 401
    assert resp.json() == {"detail": "Invalid or missing API key"}


def test_a_rejected_request_never_reaches_the_device(client):
    client.headers.update({"X-API-Key": "wrong"})

    client.post("/smart-home/timer", params={"item": "fan", "seconds": 60})

    assert client.app.state.timer_store.pending() == []


def test_the_right_key_is_accepted(client):
    resp = client.post("/smart-home/toggle", params={"item": "fan"}, headers={"X-API-Key": API_KEY})

    assert resp.status_code == 200


def test_health_does_not_need_the_key(env):
    with TestClient(app) as anonymous:
        assert anonymous.get("/health").status_code == 200


async def test_the_middleware_rejects_before_reading_the_body(caplog):
    async def downstream(scope, receive, send):
        raise AssertionError("the request reached the app")

    async def receive():
        raise AssertionError("the body was read")

    sent = []

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "path": "/telegram/message",
        "headers": [(b"content-length", b"150000000")],
        "client": ("192.0.2.7", 5000),
        "app": SimpleNamespace(state=SimpleNamespace(api_key="the-real-key-0123456789")),
    }

    await ApiKeyMiddleware(downstream)(scope, receive, send)

    assert sent[0]["status"] == 401
    assert json.loads(sent[1]["body"]) == {"detail": "Invalid or missing API key"}
    assert caplog.records[0].client == "192.0.2.7"
    assert caplog.records[0].path == "/telegram/message"


def test_a_malformed_body_without_key_is_still_401(env):
    with TestClient(app) as anonymous:
        resp = anonymous.post(
            "/telegram/message", content="not json", headers={"Content-Type": "application/json"}
        )

    assert resp.status_code == 401


@pytest.mark.parametrize(
    "sent",
    [
        API_KEY[:3],
        API_KEY[:-1],
        API_KEY + "x",
        API_KEY[:3] + "z" * (len(API_KEY) - 3),
        API_KEY.upper(),
    ],
)
def test_only_the_exact_key_is_accepted(client, sent):
    resp = client.post(
        "/smart-home/toggle", params={"item": "fan"}, headers={"X-API-Key": sent}
    )

    assert resp.status_code == 401


@pytest.mark.parametrize("path", ["/healthz", "/health/x", "/h", "/healthcheck", "/"])
def test_only_the_exact_health_path_is_open(env, path):
    with TestClient(app) as anonymous:
        assert anonymous.get(path).status_code == 401


def test_the_router_dependency_also_rejects_on_its_own():
    isolated = FastAPI()
    isolated.state.api_key = "the-real-key-0123456789"
    isolated.include_router(smart_home.router)

    resp = TestClient(isolated).post("/smart-home/toggle", params={"item": "fan"})

    assert resp.status_code == 401
    assert resp.json() == {"detail": "Invalid or missing API key"}
