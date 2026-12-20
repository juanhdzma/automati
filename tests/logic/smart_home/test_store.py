import sqlite3

import pytest

from automati.logic.smart_home.store import MIGRATIONS, TimerStatus, TimerStore
from fakes import get_timer, pending_timers


def test_add_stores_run_at_and_created_at_from_the_given_clock(store):
    timer = store.add(item="fan", seconds=60, now=1000.0)

    assert (timer.created_at, timer.run_at, timer.status) == (1000.0, 1060.0, "pending")


def test_a_timer_survives_a_process_restart(store, db_path):
    timer = store.add(item="fan", seconds=1800, now=1000.0)
    store.close()

    revived = pending_timers(TimerStore(db_path))

    assert [(t.id, t.item, t.run_at) for t in revived] == [(timer.id, "fan", 2800.0)]


def test_due_includes_the_exact_deadline_and_excludes_the_rest(store):
    due = store.add(item="light", seconds=60, now=1000.0)
    store.add(item="fan", seconds=61, now=1000.0)

    assert [t.id for t in store.due(now=1059.9)] == []
    assert [t.id for t in store.due(now=1060.0)] == [due.id]


def test_due_and_pending_are_ordered_by_run_at(store):
    late = store.add(item="fan", seconds=900, now=1000.0)
    soon = store.add(item="light", seconds=60, now=1000.0)

    assert [t.id for t in pending_timers(store)] == [soon.id, late.id]
    assert [t.id for t in store.due(now=5000.0)] == [soon.id, late.id]


def test_mark_stores_status_and_detail(store):
    timer = store.add(item="fan", seconds=60, now=1000.0)

    store.mark(timer.id, TimerStatus.FAILED, "DeviceUnavailable: no responde")

    saved = get_timer(store, timer.id)
    assert (saved.status, saved.detail) == ("failed", "DeviceUnavailable: no responde")
    assert pending_timers(store) == []
    assert store.pending_count() == 0


def test_a_new_timer_supersedes_the_pending_one_of_the_same_item(store):
    first = store.add(item="fan", seconds=1800, now=1000.0)
    other_item = store.add(item="light", seconds=1800, now=1000.0)

    second = store.add(item="fan", seconds=60, now=1100.0)

    assert {t.id for t in pending_timers(store)} == {second.id, other_item.id}
    assert store.pending_count() == 2
    replaced = get_timer(store, first.id)
    assert (replaced.status, replaced.detail) == ("superseded", f"replaced by {second.id}")


@pytest.mark.parametrize(
    "status", [TimerStatus.DONE, TimerStatus.FAILED, TimerStatus.EXPIRED]
)
def test_a_new_timer_only_supersedes_pending_ones(store, status):
    finished = store.add(item="fan", seconds=10, now=1000.0)
    store.mark(finished.id, status, "kept as is")

    store.add(item="fan", seconds=60, now=1100.0)

    saved = get_timer(store, finished.id)
    assert (saved.status, saved.detail) == (status, "kept as is")


@pytest.mark.parametrize("status", [TimerStatus.DONE, TimerStatus.FAILED])
def test_due_excludes_timers_that_are_not_pending(store, status):
    timer = store.add(item="fan", seconds=10, now=1000.0)
    store.mark(timer.id, status)

    assert store.due(now=5000.0) == []


@pytest.mark.parametrize("status", list(TimerStatus)[1:])
def test_purge_removes_finished_timers_of_every_final_status(store, status):
    timer = store.add(item="fan", seconds=10, now=1000.0)
    store.mark(timer.id, status)

    assert store.purge_finished(run_before=2000.0) == 1
    assert get_timer(store, timer.id) is None


def test_purge_keeps_pending_and_recent_timers(store):
    recent_done = store.add(item="light", seconds=10, now=5000.0)
    old_pending = store.add(item="curtain", seconds=10, now=1000.0)
    store.mark(recent_done.id, TimerStatus.DONE)

    assert store.purge_finished(run_before=2000.0) == 0

    assert get_timer(store, recent_done.id).status == "done"
    assert get_timer(store, old_pending.id).status == "pending"


def test_purge_keeps_a_timer_that_runs_exactly_at_the_cutoff(store):
    at_cutoff = store.add(item="fan", seconds=1000, now=1000.0)
    before_cutoff = store.add(item="light", seconds=999, now=1000.0)
    store.mark(at_cutoff.id, TimerStatus.DONE)
    store.mark(before_cutoff.id, TimerStatus.DONE)

    assert store.purge_finished(run_before=2000.0) == 1

    assert get_timer(store, at_cutoff.id) is not None
    assert get_timer(store, before_cutoff.id) is None


def _user_version(store: TimerStore) -> int:
    return store._db.execute("PRAGMA user_version").fetchone()[0]


def test_a_fresh_database_ends_at_the_latest_version(store):

    assert _user_version(store) == len(MIGRATIONS)
    indexes = store._db.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
    assert "idx_timers_pending" in [row["name"] for row in indexes]


def test_reopening_an_up_to_date_database_keeps_its_rows(store, db_path):
    timer = store.add(item="fan", seconds=60, now=1000.0)
    store.close()

    reopened = TimerStore(db_path)

    assert _user_version(reopened) == len(MIGRATIONS)
    assert [t.id for t in pending_timers(reopened)] == [timer.id]


def test_a_database_with_the_old_unversioned_schema_migrates_keeping_its_rows(db_path):
    old = sqlite3.connect(db_path)
    old.executescript(
        """
        CREATE TABLE timers (
            id TEXT PRIMARY KEY, item TEXT NOT NULL, run_at REAL NOT NULL,
            created_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending', detail TEXT
        );
        CREATE INDEX idx_timers_pending ON timers (status, run_at);
        INSERT INTO timers VALUES ('a', 'fan', 2000.0, 1000.0, 'pending', NULL);
        INSERT INTO timers VALUES ('b', 'light', 1500.0, 1000.0, 'done', 'ok');
        """
    )
    old.close()

    store = TimerStore(db_path)

    assert _user_version(store) == len(MIGRATIONS)
    assert [(t.id, t.item, t.run_at, t.created_at) for t in pending_timers(store)] == [
        ("a", "fan", 2000.0, 1000.0)
    ]
    done = get_timer(store, "b")
    assert (done.status, done.detail) == ("done", "ok")
    store.add(item="fan", seconds=10, now=3000.0)


def test_the_database_rejects_an_unknown_status(store):
    timer = store.add(item="fan", seconds=60, now=1000.0)

    with pytest.raises(sqlite3.IntegrityError):
        store._db.execute("UPDATE timers SET status = 'bogus' WHERE id = ?", (timer.id,))


def test_a_timer_read_back_has_a_typed_status(store):
    timer = store.add(item="fan", seconds=60, now=1000.0)

    [due] = store.due(now=2000.0)

    assert due.id == timer.id
    assert type(due.status) is TimerStatus
