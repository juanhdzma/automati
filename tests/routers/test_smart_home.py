import pytest

from automati.logic.smart_home import tv as tv_module
from automati.logic.smart_home.devices import DEVICES
from automati.logic.smart_home.tv import TvRemote
from automati.main import app
from automati.routers.smart_home import get_device_client, get_tv_remote
from fakes import FakeClient, FakeRemote


def test_toggle_returns_the_full_contract(client):
    resp = client.post("/smart-home/toggle", params={"item": "fan"})

    assert resp.status_code == 200
    assert resp.json() == {
        "item": "fan", "label": "Ventilador", "previous_state": "off", "state": "on"
    }


def test_toggle_with_a_desired_state_is_idempotent(client):
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["on"])

    resp = client.post("/smart-home/toggle", params={"item": "fan", "state": "on"})

    assert resp.json() == {
        "item": "fan", "label": "Ventilador", "previous_state": "on", "state": "on"
    }


def test_toggle_rejects_a_state_the_device_does_not_have(client):
    resp = client.post("/smart-home/toggle", params={"item": "fan", "state": "open"})

    assert resp.status_code == 422
    assert resp.json()["detail"] == "'Ventilador' accepts on or off, not open"


def test_toggle_curtain_uses_open_and_closed(client):
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["open"])

    resp = client.post("/smart-home/toggle", params={"item": "curtain"})

    assert resp.json() == {
        "item": "curtain", "label": "Cortina", "previous_state": "open", "state": "closed"
    }


def test_toggle_tv_goes_through_the_remote(client, monkeypatch):
    FakeRemote.instances, FakeRemote.events = [], []
    FakeRemote.is_on, FakeRemote.connect_error, FakeRemote.connect_delay = True, None, 0
    monkeypatch.setattr(tv_module, "AndroidTVRemote", FakeRemote)
    monkeypatch.setattr(tv_module, "PRESS_SECONDS", 0)
    monkeypatch.setattr(tv_module, "SETTLE_SECONDS", 0)
    app.dependency_overrides[get_tv_remote] = lambda: TvRemote("192.0.2.10", "c.pem", "k.pem")

    resp = client.post("/smart-home/toggle", params={"item": "tv"})

    assert resp.json() == {"item": "tv", "label": "TV", "previous_state": "on", "state": "off"}


@pytest.mark.parametrize(("is_on", "state", "presses"), [(True, "on", 0), (True, "off", 2)])
def test_toggle_tv_passes_the_desired_state_through(client, monkeypatch, is_on, state, presses):
    FakeRemote.instances, FakeRemote.events = [], []
    FakeRemote.is_on, FakeRemote.connect_error, FakeRemote.connect_delay = is_on, None, 0
    monkeypatch.setattr(tv_module, "AndroidTVRemote", FakeRemote)
    monkeypatch.setattr(tv_module, "PRESS_SECONDS", 0)
    monkeypatch.setattr(tv_module, "SETTLE_SECONDS", 0)
    app.dependency_overrides[get_tv_remote] = lambda: TvRemote("192.0.2.10", "c.pem", "k.pem")

    resp = client.post("/smart-home/toggle", params={"item": "tv", "state": state})

    assert resp.json()["state"] == state
    assert len(FakeRemote.instances[0].keys) == presses


def test_tv_without_host_is_503(client):
    app.dependency_overrides[get_tv_remote] = lambda: TvRemote(None, "c.pem", "k.pem")
    resp = client.post("/smart-home/toggle", params={"item": "tv"})

    assert resp.status_code == 503
    assert "TV_HOST" in resp.json()["detail"]


def test_unknown_item_is_422(client):
    assert client.post("/smart-home/toggle", params={"item": "microondas"}).status_code == 422


def test_timer_turns_on_and_leaves_a_pending_turn_off(client):
    resp = client.post("/smart-home/timer", params={"item": "fan", "seconds": 1800})

    assert resp.status_code == 200
    assert resp.json() == {
        "item": "fan", "label": "Ventilador", "state": "on", "off_in_seconds": 1800
    }
    [timer] = client.app.state.timer_store.pending()
    assert (timer.item, timer.run_at - timer.created_at) == ("fan", 1800)


def test_a_second_timer_for_the_same_item_replaces_the_first(client):
    client.post("/smart-home/timer", params={"item": "fan", "seconds": 1800})
    client.post("/smart-home/timer", params={"item": "fan", "seconds": 600})

    [timer] = client.app.state.timer_store.pending()
    assert timer.run_at - timer.created_at == 600


@pytest.mark.parametrize(("seconds", "status"), [(0, 422), (1, 200), (86400, 200), (86401, 422)])
def test_timer_seconds_bounds(client, seconds, status):
    resp = client.post("/smart-home/timer", params={"item": "fan", "seconds": seconds})

    assert resp.status_code == status


@pytest.mark.parametrize("item", ["curtain", "tv"])
def test_timer_only_accepts_switches(client, item):
    resp = client.post("/smart-home/timer", params={"item": item, "seconds": 60})

    assert resp.status_code == 422
    assert client.app.state.timer_store.pending() == []


@pytest.mark.parametrize("path", ["/smart-home/toggle", "/smart-home/timer"])
def test_device_unavailable_is_503(client, path):
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["unavailable"])

    resp = client.post(path, params={"item": "fan", "seconds": 60})

    assert resp.status_code == 503
    assert resp.json() == {"detail": f"'{DEVICES['fan'].label}' is not responding"}
