import pytest
from fastapi.testclient import TestClient

from automati.main import app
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
