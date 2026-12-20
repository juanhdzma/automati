import pytest

from automati.logic.smart_home import tv as tv_module
from automati.logic.smart_home.devices import DEVICES
from automati.logic.smart_home.tv import TvRemote
from automati.main import app
from automati.routers.smart_home import get_device_client, get_tv_remote
from fakes import TV_HOST, FakeClient, FakeRemote, pending_timers


def test_toggle_returns_the_full_contract(client):
    resp = client.post("/smart-home/toggle", params={"item": "fan"})

    assert resp.status_code == 200
    assert resp.json() == {
        "item": "fan", "label": "Ventilador", "previous_state": "off", "state": "on"
    }


def test_toggle_rejects_a_state_the_device_does_not_have(client):
    resp = client.post("/smart-home/toggle", params={"item": "fan", "state": "open"})

    assert resp.status_code == 422
    assert resp.json()["detail"] == "'Ventilador' accepts on or off, not open"


def test_toggle_tv_goes_through_the_remote(client, monkeypatch):
    FakeRemote.is_on = True
    monkeypatch.setattr(tv_module, "AndroidTVRemote", FakeRemote)
    monkeypatch.setattr(tv_module, "PRESS_SECONDS", 0)
    app.dependency_overrides[get_tv_remote] = lambda: TvRemote(TV_HOST, "c.pem", "k.pem")

    resp = client.post("/smart-home/toggle", params={"item": "tv"})

    assert resp.json() == {"item": "tv", "label": "TV", "previous_state": "on", "state": "off"}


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
    [timer] = pending_timers(client.app.state.timer_store)
    assert (timer.item, timer.run_at - timer.created_at) == ("fan", 1800)


def test_a_second_timer_for_the_same_item_replaces_the_first(client):
    client.post("/smart-home/timer", params={"item": "fan", "seconds": 1800})
    client.post("/smart-home/timer", params={"item": "fan", "seconds": 600})

    [timer] = pending_timers(client.app.state.timer_store)
    assert timer.run_at - timer.created_at == 600


@pytest.mark.parametrize("seconds", [None, "abc", "1.5", "0", "-1"])
def test_timer_rejects_seconds_that_are_not_a_positive_integer(client, seconds):
    params = {"item": "fan"} if seconds is None else {"item": "fan", "seconds": seconds}

    resp = client.post("/smart-home/timer", params=params)

    assert resp.status_code == 422
    assert pending_timers(client.app.state.timer_store) == []


def test_toggle_rejects_a_state_that_does_not_exist(client):
    resp = client.post("/smart-home/toggle", params={"item": "fan", "state": "banana"})

    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("state: ")


@pytest.mark.parametrize(("seconds", "status"), [(0, 422), (1, 200), (86400, 200), (86401, 422)])
def test_timer_seconds_bounds(client, seconds, status):
    resp = client.post("/smart-home/timer", params={"item": "fan", "seconds": seconds})

    assert resp.status_code == status


@pytest.mark.parametrize("item", ["curtain", "tv"])
def test_timer_only_accepts_switches(client, item):
    resp = client.post("/smart-home/timer", params={"item": item, "seconds": 60})

    assert resp.status_code == 422
    assert pending_timers(client.app.state.timer_store) == []


@pytest.mark.parametrize("path", ["/smart-home/toggle", "/smart-home/timer"])
def test_device_unavailable_is_503(client, path):
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["unavailable"])

    resp = client.post(path, params={"item": "fan", "seconds": 60})

    assert resp.status_code == 503
    assert resp.json() == {"detail": f"'{DEVICES['fan'].label}' is not responding"}
    assert pending_timers(client.app.state.timer_store) == []
