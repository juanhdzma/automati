import pytest
from fastapi.testclient import TestClient

from automati.main import app, create_app
from automati.routers.smart_home import get_device_client
from fakes import API_KEY, FakeClient

PHONE = "192.168.78.10"
PROXY = "172.21.0.7"
WIDGET = {"X-Client": "widget"}


@pytest.fixture
def fake_device_client():
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["off"])
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def trusted_env(env, monkeypatch, fake_device_client):
    monkeypatch.setenv("TRUSTED_CLIENTS", f"{PHONE}, 10.8.0.0/24")
    monkeypatch.setenv("TRUSTED_PROXIES", "172.21.0.0/16")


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
    resp = call("192.168.78.99", {"X-API-Key": API_KEY})

    assert resp.status_code == 200


def test_the_allowlist_is_empty_by_default(env, fake_device_client):
    assert call(PHONE, WIDGET).status_code == 401


@pytest.mark.parametrize("path", ["/smart-home", "/smart-homeevil/toggle"])
def test_the_bypass_needs_the_smart_home_prefix_with_its_slash(trusted_env, path):
    assert call(PHONE, WIDGET, path=path).status_code == 401


def test_a_wrong_key_does_not_cancel_the_trusted_widget_bypass(trusted_env):
    resp = call(PHONE, {**WIDGET, "X-API-Key": "wrong"})

    assert resp.status_code == 200


def test_a_wrong_key_from_an_untrusted_address_is_still_401(trusted_env):
    assert call("192.168.78.99", {**WIDGET, "X-API-Key": "wrong"}).status_code == 401


def test_a_trusted_widget_can_start_a_timer(trusted_env):
    resp = call(PHONE, WIDGET, path="/smart-home/timer", params={"item": "fan", "seconds": 60})

    assert resp.status_code == 200
    assert resp.json()["off_in_seconds"] == 60


def host_call(host, headers=None, path="/smart-home/toggle", params=None, method="POST"):
    rebinding_app = create_app()
    rebinding_app.dependency_overrides[get_device_client] = lambda: FakeClient(["off"])
    with TestClient(rebinding_app, base_url=f"http://{host}", client=(PHONE, 5000)) as c:
        return c.request(
            method, path, params=params or {"item": "fan"}, headers=headers or WIDGET
        )


def test_a_host_outside_allowed_hosts_is_refused_before_auth(trusted_env, monkeypatch):
    monkeypatch.setenv("ALLOWED_HOSTS", "automati.lan")

    resp = host_call("evil.example")

    assert resp.status_code == 400
    assert resp.text == "Invalid host header"


def test_a_host_in_allowed_hosts_goes_through(trusted_env, monkeypatch):
    monkeypatch.setenv("ALLOWED_HOSTS", "automati.lan")

    assert host_call("automati.lan").status_code == 200
    assert host_call("automati.lan:8000").status_code == 200


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
def test_the_healthcheck_host_is_always_allowed(trusted_env, monkeypatch, host):
    monkeypatch.setenv("ALLOWED_HOSTS", "automati.lan")

    assert host_call(host, path="/health", params={"x": "1"}, method="GET").status_code == 200


def test_any_host_is_accepted_when_allowed_hosts_is_unset(trusted_env, monkeypatch):
    monkeypatch.delenv("ALLOWED_HOSTS", raising=False)

    assert host_call("evil.example").status_code == 200
