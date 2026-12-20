import asyncio
import sqlite3

import pytest

from automati.logic.smart_home import schedule
from automati.logic.smart_home.devices import DEVICES
from automati.logic.smart_home.errors import DeviceUnavailable, UnsupportedTimerItem
from automati.logic.smart_home.store import TimerStatus, TimerStore
from fakes import FakeClient

NOW = 1000.0


def _store(tmp_path) -> TimerStore:
    return TimerStore(str(tmp_path / "timers.db"))


async def _wait_for(condition, timeout=2.0):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.005)


async def test_start_timer_turns_on_now_and_stores_the_turn_off(tmp_path):
    store, client = _store(tmp_path), FakeClient(["off"])

    result = await schedule.start_timer(client, store, "fan", seconds=1800, clock=lambda: NOW)

    assert ("set_power", DEVICES["fan"].dev_id, True) in client.calls
    assert result.state == "on"
    [timer] = store.pending()
    assert (timer.item, timer.run_at) == ("fan", NOW + 1800)


async def test_start_timer_replaces_the_previous_timer_of_the_item(tmp_path):
    store, client = _store(tmp_path), FakeClient(["on"])

    await schedule.start_timer(client, store, "fan", seconds=1800, clock=lambda: NOW)
    await schedule.start_timer(client, store, "fan", seconds=60, clock=lambda: NOW)

    assert [t.run_at for t in store.pending()] == [NOW + 60]


async def test_start_timer_rejects_items_that_are_not_switches(tmp_path):
    store, client = _store(tmp_path), FakeClient(["closed"])

    with pytest.raises(UnsupportedTimerItem):
        await schedule.start_timer(client, store, "curtain", seconds=60)

    assert client.calls == []
    assert store.pending() == []


async def test_a_failing_store_switches_the_device_back_off(tmp_path):
    store, client = _store(tmp_path), FakeClient(["off"])
    store.close()

    with pytest.raises(sqlite3.ProgrammingError):
        await schedule.start_timer(client, store, "fan", seconds=60, clock=lambda: NOW)

    fan = DEVICES["fan"].dev_id
    assert [c for c in client.calls if c[0] == "set_power"] == [
        ("set_power", fan, True),
        ("set_power", fan, False),
    ]


async def test_a_failing_rollback_does_not_hide_the_store_error(tmp_path, caplog):
    store = _store(tmp_path)
    client = FakeClient(["off"])
    store.close()
    real_set_power = client.set_power

    async def set_power(device, on):
        if not on:
            raise DeviceUnavailable("off failed")
        await real_set_power(device, on)

    client.set_power = set_power

    with pytest.raises(sqlite3.ProgrammingError):
        await schedule.start_timer(client, store, "fan", seconds=60, clock=lambda: NOW)

    assert "Could not switch the device back off" in [r.getMessage() for r in caplog.records]


async def test_a_timer_of_an_unknown_item_fails_without_blocking_the_others(tmp_path):
    store, client = _store(tmp_path), FakeClient(["on"])
    ghost = store.add(item="ghost", seconds=10, now=NOW)
    fan = store.add(item="fan", seconds=11, now=NOW)

    await schedule.run_due(client, store, now=NOW + 30)

    failed = store.get(ghost.id)
    assert (failed.status, failed.detail) == ("failed", "KeyError: 'ghost'")
    assert store.get(fan.id).status == "done"


async def test_run_due_turns_off_a_due_timer(tmp_path):
    store, client = _store(tmp_path), FakeClient(["on"])
    timer = store.add(item="fan", seconds=10, now=NOW)

    await schedule.run_due(client, store, now=NOW + 10)

    assert ("set_power", DEVICES["fan"].dev_id, False) in client.calls
    assert store.get(timer.id).status == "done"


async def test_run_due_leaves_a_timer_that_is_not_due_yet(tmp_path):
    store, client = _store(tmp_path), FakeClient(["on"])
    store.add(item="fan", seconds=10, now=NOW)

    await schedule.run_due(client, store, now=NOW + 9.9)

    assert client.calls == []
    assert len(store.pending()) == 1


async def test_a_timer_exactly_at_the_limit_still_runs(tmp_path):
    store, client = _store(tmp_path), FakeClient(["on"])
    timer = store.add(item="fan", seconds=10, now=NOW)

    await schedule.run_due(client, store, now=NOW + 10 + schedule.MAX_LATE_SECONDS)

    assert store.get(timer.id).status == "done"


async def test_a_timer_past_the_limit_expires_without_touching_the_device(tmp_path):
    store, client = _store(tmp_path), FakeClient(["on"])
    timer = store.add(item="fan", seconds=10, now=NOW)

    await schedule.run_due(client, store, now=NOW + 10 + schedule.MAX_LATE_SECONDS + 1)

    expired = store.get(timer.id)
    assert (expired.status, expired.detail) == ("expired", "expired 3601s ago")
    assert client.calls == []


async def test_an_offline_device_fails_its_timer_but_not_the_others(tmp_path):
    store = _store(tmp_path)
    client = FakeClient(["on"], unavailable={DEVICES["fan"].dev_id})
    fan = store.add(item="fan", seconds=10, now=NOW)
    light = store.add(item="light", seconds=11, now=NOW)

    await schedule.run_due(client, store, now=NOW + 30)

    failed = store.get(fan.id)
    assert failed.status == "failed"
    assert "is not responding" in failed.detail
    assert store.get(light.id).status == "done"
    assert ("set_power", DEVICES["light"].dev_id, False) in client.calls


async def test_runner_applies_timers_that_come_due_and_survives_a_failing_tick(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(schedule, "TICK_SECONDS", 0.005)
    real_run_due, ticks = schedule.run_due, []

    async def flaky_run_due(client, store, now):
        ticks.append(now)
        if len(ticks) == 1:
            raise RuntimeError("store hiccup")
        await real_run_due(client, store, now)

    monkeypatch.setattr(schedule, "run_due", flaky_run_due)
    store, client = _store(tmp_path), FakeClient(["on"])
    timer = store.add(item="fan", seconds=10, now=NOW)

    task = asyncio.create_task(schedule.runner(client, store, clock=lambda: NOW + 20))
    try:
        await _wait_for(lambda: store.get(timer.id).status == "done")
    finally:
        task.cancel()

    assert len(ticks) >= 2
    assert not store.pending()


async def test_runner_purges_old_finished_timers_on_start(tmp_path, monkeypatch):
    monkeypatch.setattr(schedule, "TICK_SECONDS", 0.005)
    store = _store(tmp_path)
    old = store.add(item="fan", seconds=10, now=NOW)
    recent = store.add(item="light", seconds=200, now=NOW)
    store.mark(old.id, TimerStatus.DONE)
    store.mark(recent.id, TimerStatus.DONE)
    clock = lambda: NOW + schedule.RETENTION_SECONDS + 100  # noqa: E731

    task = asyncio.create_task(schedule.runner(FakeClient(["on"]), store, clock=clock))
    try:
        await _wait_for(lambda: store.get(old.id) is None)
    finally:
        task.cancel()

    assert store.get(recent.id).status == "done"
