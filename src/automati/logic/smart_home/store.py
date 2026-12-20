import sqlite3
import uuid
from dataclasses import dataclass
from enum import StrEnum

SCHEMA = """
CREATE TABLE IF NOT EXISTS timers (
    id         TEXT PRIMARY KEY,
    item       TEXT NOT NULL,
    run_at     REAL NOT NULL,
    created_at REAL NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',
    detail     TEXT
);
CREATE INDEX IF NOT EXISTS idx_timers_pending ON timers (status, run_at);
"""


class TimerStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"
    EXPIRED = "expired"
    SUPERSEDED = "superseded"


@dataclass(frozen=True)
class Timer:
    id: str
    item: str
    run_at: float
    created_at: float
    status: str
    detail: str | None = None


class TimerStore:
    def __init__(self, path: str) -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def add(self, item: str, seconds: int, now: float) -> Timer:
        timer = Timer(
            id=uuid.uuid4().hex[:12],
            item=item,
            run_at=now + seconds,
            created_at=now,
            status=TimerStatus.PENDING.value,
        )
        with self._db:
            self._db.execute(
                "UPDATE timers SET status = ?, detail = ? WHERE item = ? AND status = ?",
                (
                    TimerStatus.SUPERSEDED.value,
                    f"reemplazado por {timer.id}",
                    item,
                    TimerStatus.PENDING.value,
                ),
            )
            self._db.execute(
                "INSERT INTO timers (id, item, run_at, created_at, status)"
                " VALUES (?, ?, ?, ?, ?)",
                (timer.id, timer.item, timer.run_at, timer.created_at, timer.status),
            )
        return timer

    def pending(self) -> list[Timer]:
        rows = self._db.execute(
            "SELECT * FROM timers WHERE status = ? ORDER BY run_at",
            (TimerStatus.PENDING.value,),
        ).fetchall()
        return [Timer(**dict(r)) for r in rows]

    def pending_count(self) -> int:
        row = self._db.execute(
            "SELECT COUNT(*) FROM timers WHERE status = ?", (TimerStatus.PENDING.value,)
        ).fetchone()
        return row[0]

    def due(self, now: float) -> list[Timer]:
        rows = self._db.execute(
            "SELECT * FROM timers WHERE status = ? AND run_at <= ? ORDER BY run_at",
            (TimerStatus.PENDING.value, now),
        ).fetchall()
        return [Timer(**dict(r)) for r in rows]

    def get(self, timer_id: str) -> Timer | None:
        row = self._db.execute("SELECT * FROM timers WHERE id = ?", (timer_id,)).fetchone()
        return Timer(**dict(row)) if row else None

    def mark(self, timer_id: str, status: TimerStatus, detail: str | None = None) -> None:
        with self._db:
            self._db.execute(
                "UPDATE timers SET status = ?, detail = ? WHERE id = ?",
                (status.value, detail, timer_id),
            )

    def purge_finished(self, run_before: float) -> int:
        with self._db:
            cursor = self._db.execute(
                "DELETE FROM timers WHERE status != ? AND run_at < ?",
                (TimerStatus.PENDING.value, run_before),
            )
        return cursor.rowcount
