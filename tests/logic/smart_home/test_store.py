from automati.logic.smart_home.store import TimerStatus, TimerStore


def _store(tmp_path) -> TimerStore:
    return TimerStore(str(tmp_path / "timers.db"))


def test_add_stores_run_at_and_created_at_from_the_given_clock(tmp_path):
    timer = _store(tmp_path).add(item="fan", seconds=60, now=1000.0)

    assert (timer.created_at, timer.run_at, timer.status) == (1000.0, 1060.0, "pending")


def test_a_timer_survives_a_process_restart(tmp_path):
    store = _store(tmp_path)
    timer = store.add(item="fan", seconds=1800, now=1000.0)
    store.close()

    revived = _store(tmp_path).pending()

    assert [(t.id, t.item, t.run_at) for t in revived] == [(timer.id, "fan", 2800.0)]


def test_due_includes_the_exact_deadline_and_excludes_the_rest(tmp_path):
    store = _store(tmp_path)
    due = store.add(item="light", seconds=60, now=1000.0)
    store.add(item="fan", seconds=61, now=1000.0)

    assert [t.id for t in store.due(now=1059.9)] == []
    assert [t.id for t in store.due(now=1060.0)] == [due.id]


def test_due_and_pending_are_ordered_by_run_at(tmp_path):
    store = _store(tmp_path)
    late = store.add(item="fan", seconds=900, now=1000.0)
    soon = store.add(item="light", seconds=60, now=1000.0)

    assert [t.id for t in store.pending()] == [soon.id, late.id]
    assert [t.id for t in store.due(now=5000.0)] == [soon.id, late.id]


def test_mark_stores_status_and_detail(tmp_path):
    store = _store(tmp_path)
    timer = store.add(item="fan", seconds=60, now=1000.0)

    store.mark(timer.id, TimerStatus.FAILED, "DeviceUnavailable: no responde")

    saved = store.get(timer.id)
    assert (saved.status, saved.detail) == ("failed", "DeviceUnavailable: no responde")
    assert store.pending() == []
    assert store.pending_count() == 0


def test_a_new_timer_supersedes_the_pending_one_of_the_same_item(tmp_path):
    store = _store(tmp_path)
    first = store.add(item="fan", seconds=1800, now=1000.0)
    other_item = store.add(item="light", seconds=1800, now=1000.0)

    second = store.add(item="fan", seconds=60, now=1100.0)

    assert {t.id for t in store.pending()} == {second.id, other_item.id}
    assert store.pending_count() == 2
    replaced = store.get(first.id)
    assert (replaced.status, replaced.detail) == ("superseded", f"reemplazado por {second.id}")


def test_purge_removes_only_finished_timers_older_than_the_limit(tmp_path):
    store = _store(tmp_path)
    old_done = store.add(item="fan", seconds=10, now=1000.0)
    recent_done = store.add(item="light", seconds=10, now=5000.0)
    old_pending = store.add(item="curtain", seconds=10, now=1000.0)
    store.mark(old_done.id, TimerStatus.DONE)
    store.mark(recent_done.id, TimerStatus.DONE)

    assert store.purge_finished(run_before=2000.0) == 1

    assert store.get(recent_done.id).status == "done"
    assert store.get(old_pending.id).status == "pending"
    assert store.purge_finished(run_before=2000.0) == 0
