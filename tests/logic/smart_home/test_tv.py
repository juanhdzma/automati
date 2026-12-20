import asyncio

import pytest
from androidtvremote2 import CannotConnect, ConnectionClosed, InvalidAuth

from automati.logic.smart_home import tv as tv_module
from automati.logic.smart_home.devices import State
from automati.logic.smart_home.errors import DeviceUnavailable, InvalidDesiredState
from automati.logic.smart_home.tv import TvRemote
from fakes import FakeRemote


@pytest.fixture
def remote(monkeypatch):
    FakeRemote.instances = []
    FakeRemote.events = []
    FakeRemote.is_on = False
    FakeRemote.connect_error = None
    FakeRemote.connect_delay = 0
    FakeRemote.ignored_presses = 0
    monkeypatch.setattr(tv_module, "AndroidTVRemote", FakeRemote)
    monkeypatch.setattr(tv_module, "PRESS_SECONDS", 0)
    monkeypatch.setattr(tv_module, "CONFIRM_TIMEOUT_SECONDS", 0.05)
    return FakeRemote


def tv() -> TvRemote:
    return TvRemote("192.0.2.10", "cert.pem", "key.pem")


@pytest.mark.parametrize(
    ("is_on", "previous", "state"), [(True, "on", "off"), (False, "off", "on")]
)
async def test_toggle_presses_power_and_reports_the_new_state(remote, is_on, previous, state):
    remote.is_on = is_on

    result = await tv().toggle()

    assert (result.label, result.previous_state, result.state) == ("TV", previous, state)
    assert remote.instances[0].args == ("automati", "cert.pem", "key.pem", "192.0.2.10")
    assert remote.instances[0].keys == [("POWER", "START_LONG"), ("POWER", "END_LONG")]
    assert remote.instances[0].disconnected


@pytest.mark.parametrize(
    ("is_on", "desired", "presses"),
    [(False, State.ON, 2), (True, State.OFF, 2), (True, State.ON, 0), (False, State.OFF, 0)],
)
async def test_a_desired_state_only_presses_power_when_it_differs(remote, is_on, desired, presses):
    remote.is_on = is_on

    result = await tv().toggle(desired)

    assert len(remote.instances[0].keys) == presses
    assert result.state == desired
    assert remote.instances[0].disconnected


async def test_a_state_the_tv_cannot_take_is_rejected_without_connecting(remote):
    with pytest.raises(InvalidDesiredState):
        await tv().toggle(State.OPEN)

    assert remote.instances == []


async def test_an_unknown_power_state_is_unavailable_and_presses_nothing(remote):
    remote.is_on = None

    with pytest.raises(DeviceUnavailable, match="does not report its state"):
        await tv().toggle()

    assert remote.instances[0].keys == []


async def test_unpaired_tv_is_unavailable_and_gets_no_key(remote):
    remote.connect_error = InvalidAuth()

    with pytest.raises(DeviceUnavailable, match="not paired"):
        await tv().toggle()

    assert remote.instances[0].keys == []
    assert remote.instances[0].disconnected


@pytest.mark.parametrize(
    "error",
    [CannotConnect(), ConnectionClosed(), TimeoutError(), ConnectionRefusedError(), FileNotFoundError()],
)
async def test_connection_failures_are_unavailable(remote, error):
    remote.connect_error = error

    with pytest.raises(DeviceUnavailable, match=f"is not responding: {type(error).__name__}"):
        await tv().toggle()

    assert remote.instances[0].disconnected


def test_hardware_timings_keep_their_calibrated_values():
    assert tv_module.PRESS_SECONDS == 0.2
    assert tv_module.CONFIRM_TIMEOUT_SECONDS == 4
    assert tv_module.MAX_PRESSES == 2
    assert tv_module.CONNECT_TIMEOUT_SECONDS == 5


async def test_power_is_held_before_it_is_released(remote, monkeypatch):
    sleeps = []
    real_sleep = asyncio.sleep

    async def spy(seconds):
        sleeps.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr(tv_module.asyncio, "sleep", spy)
    monkeypatch.setattr(tv_module, "PRESS_SECONDS", 0.2)

    await tv().toggle()

    assert sleeps == [0.2]


async def test_an_ignored_press_is_repeated_until_the_tv_changes(remote):
    remote.is_on = False
    remote.ignored_presses = 1

    result = await tv().toggle()

    assert result.state == "on"
    assert len(remote.instances[0].keys) == 4


async def test_a_tv_that_keeps_ignoring_power_is_unavailable(remote):
    remote.is_on = False
    remote.ignored_presses = 5

    with pytest.raises(DeviceUnavailable, match="did not turn on"):
        await tv().toggle()

    assert len(remote.instances[0].keys) == 4
    assert remote.instances[0].disconnected


async def test_a_connection_that_hangs_times_out(remote, monkeypatch):
    monkeypatch.setattr(tv_module, "CONNECT_TIMEOUT_SECONDS", 0.01)
    remote.connect_delay = 5

    with pytest.raises(DeviceUnavailable, match="TimeoutError"):
        await tv().toggle()

    assert remote.instances[0].keys == []


async def test_without_host_the_tv_is_unavailable_and_nothing_connects(remote):
    with pytest.raises(DeviceUnavailable, match="TV_HOST"):
        await TvRemote(None, "cert.pem", "key.pem").toggle()

    assert remote.instances == []


async def test_concurrent_toggles_do_not_share_a_connection(remote):
    await asyncio.gather(tv().toggle(), tv().toggle())
    assert remote.events == ["connect", "connect", "disconnect", "disconnect"]

    remote.events.clear()
    shared = tv()
    await asyncio.gather(shared.toggle(), shared.toggle())
    assert remote.events == ["connect", "disconnect", "connect", "disconnect"]
