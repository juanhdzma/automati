import asyncio
import logging
import time
from collections.abc import Callable

from .client import TuyaClient
from .devices import DEVICES, TIMER_ITEMS
from .errors import UnsupportedTimerItem
from .store import TimerStatus, TimerStore
from .toggle import ToggleResult, set_power

logger = logging.getLogger(__name__)

TICK_SECONDS = 10.0
MAX_LATE_SECONDS = 3600.0
MAX_TIMER_SECONDS = 86400
RETENTION_SECONDS = 30 * 24 * 3600.0


async def start_timer(
    client: TuyaClient,
    store: TimerStore,
    item: str,
    seconds: int,
    clock: Callable[[], float] = time.time,
) -> ToggleResult:
    if item not in TIMER_ITEMS:
        raise UnsupportedTimerItem(item)
    device = DEVICES[item]
    result = await set_power(client, device, on=True)
    try:
        store.add(item=item, seconds=seconds, now=clock())
    except Exception:
        logger.exception(
            "Could not store the timer, switching the device back off", extra={"item": item}
        )
        try:
            await set_power(client, device, on=False)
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
            await set_power(client, DEVICES[timer.item], on=False)
        except Exception as exc:
            logger.exception("Timer failed", extra={"timer_id": timer.id})
            store.mark(timer.id, TimerStatus.FAILED, f"{type(exc).__name__}: {exc}")
        else:
            logger.info("Timer applied", extra={"timer_id": timer.id, "item": timer.item})
            store.mark(timer.id, TimerStatus.DONE)


async def runner(
    client: TuyaClient, store: TimerStore, clock: Callable[[], float] = time.time
) -> None:
    purged = store.purge_finished(clock() - RETENTION_SECONDS)
    if purged:
        logger.info("Finished timers purged", extra={"count": purged})

    pending_count = store.pending_count()
    if pending_count:
        logger.info("Pending timers recovered from the store", extra={"count": pending_count})

    while True:
        try:
            await run_due(client, store, clock())
        except Exception:
            # If the loop dies, pending turn-offs would hang silently.
            logger.exception("Error in the scheduler loop")
        await asyncio.sleep(TICK_SECONDS)
