import asyncio

import pytest

from automati.logic.smart_home import toggle as toggle_logic
from automati.logic.smart_home.devices import DEVICES
from automati.logic.smart_home.errors import DeviceUnavailable
from fakes import FakeClient

LIGHT = DEVICES["light"]
CURTAIN = DEVICES["curtain"]


@pytest.mark.parametrize(
    ("device", "current", "on", "result_state"),
    [
        (LIGHT, "on", False, "off"),
        (LIGHT, "off", True, "on"),
        (CURTAIN, "open", False, "closed"),
        (CURTAIN, "closed", True, "open"),
    ],
)
async def test_toggle_flips_the_current_state(device, current, on, result_state):
    client = FakeClient([current])

    result = await toggle_logic.toggle(client, device)

    assert client.calls == [("get_state", device.dev_id), ("set_power", device.dev_id, on)]
    assert (result.label, result.previous_state, result.state) == (
        device.label, current, result_state
    )


async def test_unavailable_device_gets_no_command():
    client = FakeClient(["unavailable"])

    with pytest.raises(DeviceUnavailable):
        await toggle_logic.toggle(client, LIGHT)

    assert [c for c in client.calls if c[0] == "set_power"] == []


async def test_set_power_sends_the_command_without_reading_the_state():
    client = FakeClient(["on"])

    result = await toggle_logic.set_power(client, LIGHT, on=False)

    assert client.calls == [("set_power", LIGHT.dev_id, False)]
    assert (result.previous_state, result.state) == (None, "off")


async def test_a_timer_off_waits_for_a_manual_toggle_on_the_same_device():
    client = FakeClient(["off"])

    await asyncio.gather(
        toggle_logic.toggle(client, LIGHT), toggle_logic.set_power(client, LIGHT, on=False)
    )

    assert client.calls == [
        ("get_state", LIGHT.dev_id),
        ("set_power", LIGHT.dev_id, True),
        ("set_power", LIGHT.dev_id, False),
    ]


async def test_concurrent_toggles_of_one_device_run_one_after_the_other():
    client = FakeClient(["off", "on"])

    first, second = await asyncio.gather(
        toggle_logic.toggle(client, LIGHT), toggle_logic.toggle(client, LIGHT)
    )

    assert (first.state, second.state) == ("on", "off")
    assert client.calls == [
        ("get_state", LIGHT.dev_id),
        ("set_power", LIGHT.dev_id, True),
        ("get_state", LIGHT.dev_id),
        ("set_power", LIGHT.dev_id, False),
    ]
