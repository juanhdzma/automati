import pytest
from fastapi.testclient import TestClient

from automati.main import app
from fakes import FakeClient
from automati.routers.smart_home import get_device_client

PHONE = "192.168.78.10"
PROXY = "172.21.0.7"
WIDGET = {"X-Client": "widget"}


@pytest.fixture
def trusted_env(env, monkeypatch):
    monkeypatch.setenv("TRUSTED_CLIENTS", f"{PHONE}, 10.8.0.0/24")
    monkeypatch.setenv("TRUSTED_PROXIES", "172.21.0.0/16")
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["off"])
    yield
    app.dependency_overrides.clear()


def call(peer, headers=None, path="/smart-home/toggle", params=None, method="POST", **kwargs):
    with TestClient(app, client=(peer, 5000)) as c:
        return c.request(
            method, path, params=params or {"item": "fan"}, headers=headers or {}, **kwargs
        )


def test_a_trusted_address_with_the_widget_header_needs_no_key(trusted_env):
    resp = call(PHONE, WIDGET)

    assert resp.status_code == 200
    assert resp.json()["state"] == "on"


def test_the_widget_header_is_required(trusted_env):
    assert call(PHONE).status_code == 401
    assert call(PHONE, {"X-Client": "browser"}).status_code == 401


def test_an_address_outside_the_allowlist_still_needs_the_key(trusted_env):
    assert call("192.168.78.99", WIDGET).status_code == 401
    assert call("10.8.1.5", WIDGET).status_code == 401


def test_a_cidr_range_in_the_allowlist_is_honoured(trusted_env):
    assert call("10.8.0.7", WIDGET).status_code == 200


def test_the_bypass_covers_only_smart_home(trusted_env):
    resp = call(PHONE, WIDGET, path="/telegram/message", params={}, json={"text": "hola"})

    assert resp.status_code == 401


def test_a_proxy_reports_the_real_client_in_x_real_ip(trusted_env):
    assert call(PROXY, {**WIDGET, "X-Real-IP": PHONE}).status_code == 200
    assert call(PROXY, {**WIDGET, "X-Real-IP": "192.168.78.99"}).status_code == 401
    assert call(PROXY, WIDGET).status_code == 401


def test_x_real_ip_from_an_untrusted_peer_is_ignored(trusted_env):
    assert call("192.168.78.99", {**WIDGET, "X-Real-IP": PHONE}).status_code == 401


def test_a_malformed_x_real_ip_is_rejected(trusted_env):
    assert call(PROXY, {**WIDGET, "X-Real-IP": "not-an-ip"}).status_code == 401


def test_the_key_still_works_from_anywhere(trusted_env):
    resp = call("192.168.78.99", {"X-API-Key": "test-api-key-0123456789"})

    assert resp.status_code == 200


def test_the_allowlist_is_empty_by_default(env):
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["off"])

    assert call(PHONE, WIDGET).status_code == 401
    app.dependency_overrides.clear()
