import pytest

from automati.logic.smart_home import client as client_module
from automati.logic.smart_home.client import TuyaClient
from automati.logic.smart_home.devices import DEVICES
from automati.logic.smart_home.errors import DeviceUnavailable
from fakes import FakeOutlet

KEYS = {device.dev_id: f"fake-{item}-key" for item, device in DEVICES.items()}


@pytest.fixture
def outlet(monkeypatch):
    monkeypatch.setattr(client_module.tinytuya, "OutletDevice", FakeOutlet)
    return FakeOutlet


@pytest.mark.parametrize(
    ("item", "dps", "state"),
    [
        ("fan", {"1": True}, "on"),
        ("fan", {"1": False}, "off"),
        ("curtain", {"1": "open", "3": 100}, "open"),
        ("curtain", {"1": "close", "3": 0}, "closed"),
        ("curtain", {"1": "open", "3": 40}, "open"),
    ],
)
async def test_get_state_translates_the_dps(outlet, item, dps, state):
    outlet.response = {"dps": dps}

    assert await TuyaClient(KEYS).get_state(DEVICES[item]) == state
    assert outlet.instances[0].closed


async def test_connection_uses_the_device_address_key_and_short_timeouts(outlet):
    outlet.response = {"dps": {"1": True}}
    device = DEVICES["light"]

    await TuyaClient(KEYS).get_state(device)

    assert outlet.instances[0].kwargs == {
        "dev_id": device.dev_id,
        "address": device.ip,
        "local_key": "fake-light-key",
        "version": device.version,
        "connection_timeout": 3,
        "connection_retry_limit": 1,
        "connection_retry_delay": 1,
    }


async def test_error_dict_is_device_unavailable_without_the_raw_error(outlet):
    outlet.response = {"Error": "Network Error: Unable to Connect", "Err": "901"}

    with pytest.raises(DeviceUnavailable) as exc_info:
        await TuyaClient(KEYS).get_state(DEVICES["fan"])

    assert str(exc_info.value) == "'Ventilador' is not responding"
    assert outlet.instances[0].closed


async def test_a_network_error_is_device_unavailable(outlet, monkeypatch, caplog):
    class Broken(FakeOutlet):
        def status(self):
            raise ConnectionResetError("reset by peer")

    monkeypatch.setattr(client_module.tinytuya, "OutletDevice", Broken)

    with pytest.raises(DeviceUnavailable, match="'Ventilador' is not responding"):
        await TuyaClient(KEYS).get_state(DEVICES["fan"])

    assert Broken.instances[-1].closed
    [record] = [r for r in caplog.records if r.getMessage() == "Device connection failed"]
    assert (record.dev_id, record.error) == (DEVICES["fan"].dev_id, "ConnectionResetError")


@pytest.mark.parametrize(
    ("item", "response"),
    [("fan", {"foo": 1}), ("fan", {"dps": {}}), ("curtain", {"dps": {"1": "open"}}), ("fan", None)],
)
async def test_unexpected_response_is_device_unavailable(outlet, item, response):
    outlet.response = response

    with pytest.raises(DeviceUnavailable, match="answered something unexpected"):
        await TuyaClient(KEYS).get_state(DEVICES[item])


@pytest.mark.parametrize(
    ("item", "on", "call"),
    [
        ("fan", True, ("set_status", True)),
        ("fan", False, ("set_status", False)),
        ("curtain", True, ("set_value", 1, "open")),
        ("curtain", False, ("set_value", 1, "close")),
    ],
)
async def test_set_power_sends_the_command_of_the_kind(outlet, item, on, call):
    outlet.response = {"dps": {}}

    await TuyaClient(KEYS).set_power(DEVICES[item], on)

    assert outlet.instances[0].calls == [call]
    assert outlet.instances[0].closed


@pytest.mark.parametrize("item", ["fan", "curtain"])
async def test_set_power_with_an_error_response_is_device_unavailable(outlet, item):
    outlet.response = {"Error": "Network Error: Unable to Connect", "Err": "901"}

    with pytest.raises(DeviceUnavailable, match="is not responding"):
        await TuyaClient(KEYS).set_power(DEVICES[item], True)

    assert outlet.instances[0].closed


def test_each_device_has_its_own_lock():
    client = TuyaClient(KEYS)

    assert client.lock(DEVICES["fan"]) is client.lock(DEVICES["fan"])
    assert client.lock(DEVICES["fan"]) is not client.lock(DEVICES["light"])
