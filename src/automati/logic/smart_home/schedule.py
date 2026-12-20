import asyncio
import logging
import time
from collections.abc import Callable

from .client import TuyaClient
from .devices import DEVICES, ToggleResult
from .store import TimerStatus, TimerStore
from .toggle import set_power_locked

logger = logging.getLogger(__name__)

TICK_SECONDS = 10.0
MAX_LATE_SECONDS = 3600.0
MAX_TIMER_SECONDS = 86400
RETENTION_SECONDS = 30 * 24 * 3600.0
PURGE_INTERVAL_SECONDS = 3600.0


async def start_timer(
    client: TuyaClient,
    store: TimerStore,
    item: str,
    seconds: int,
    clock: Callable[[], float] = time.time,
) -> ToggleResult:
    device = DEVICES[item]
    result = await set_power_locked(client, device, on=True)
    try:
        store.add(item=item, seconds=seconds, now=clock())
    except Exception:
        logger.exception(
            "Could not store the timer, switching the device back off", extra={"item": item}
        )
        try:
            await set_power_locked(client, device, on=False)
        except Exception:
            logger.exception("Could not switch the device back off", extra={"item": item})
        raise
    return result


async def run_due(client: TuyaClient, store: TimerStore, now: float) -> None:
    for timer in store.due(now):
        late = now - timer.run_at
        # After a long outage, turning something off hours late matches no one's intent: drop it.
        if late > MAX_LATE_SECONDS:
            logger.warning(
                "Timer expired too long ago, dropped",
                extra={"timer_id": timer.id, "late_seconds": round(late)},
            )
            store.mark(timer.id, TimerStatus.EXPIRED, f"expired {round(late)}s ago")
            continue

        # Not retried: there is no way to know whether the previous command reached the device.
        try:
            await set_power_locked(client, DEVICES[timer.item], on=False)
        except Exception as exc:
            logger.exception("Timer failed", extra={"timer_id": timer.id})
            store.mark(timer.id, TimerStatus.FAILED, f"{type(exc).__name__}: {exc}")
        else:
            logger.info("Timer applied", extra={"timer_id": timer.id, "item": timer.item})
            store.mark(timer.id, TimerStatus.DONE)


def purge_old_timers(store: TimerStore, now: float) -> None:
    purged = store.purge_finished(now - RETENTION_SECONDS)
    if purged:
        logger.info("Finished timers purged", extra={"count": purged})


def log_recovered_timers(store: TimerStore) -> None:
    pending_count = store.pending_count()
    if pending_count:
        logger.info("Pending timers recovered from the store", extra={"count": pending_count})


async def runner(
    client: TuyaClient, store: TimerStore, clock: Callable[[], float] = time.time
) -> None:
    last_purge: float | None = None
    try:
        log_recovered_timers(store)
    except Exception:
        logger.exception("Could not read the pending timers at startup")

    while True:
        now = clock()
        if last_purge is None or now - last_purge >= PURGE_INTERVAL_SECONDS:
            try:
                purge_old_timers(store, now)
                last_purge = now
            except Exception:
                logger.exception("Could not purge the finished timers")
        try:
            await run_due(client, store, now)
        except Exception:
            # If the loop dies, pending turn-offs would hang silently.
            logger.exception("Error in the scheduler loop")
        await asyncio.sleep(TICK_SECONDS)
