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
        logger.exception("No se pudo guardar el timer, se apaga el device", extra={"item": item})
        await set_power(client, device, on=False)
        raise
    return result


async def run_due(client: TuyaClient, store: TimerStore, now: float) -> None:
    for timer in store.due(now):
        late = now - timer.run_at
        # Tras un corte largo, apagar horas tarde no cumple ninguna intencion: se descarta.
        if late > MAX_LATE_SECONDS:
            logger.warning(
                "Timer vencido hace demasiado, se descarta",
                extra={"timer_id": timer.id, "late_seconds": round(late)},
            )
            store.mark(timer.id, TimerStatus.EXPIRED, f"vencio hace {round(late)}s")
            continue

        device = DEVICES[timer.item]
        # No se reintenta: no se sabe si el comando anterior llego al device.
        try:
            await set_power(client, device, on=False)
        except Exception as exc:
            logger.exception("Timer fallo", extra={"timer_id": timer.id})
            store.mark(timer.id, TimerStatus.FAILED, f"{type(exc).__name__}: {exc}")
        else:
            logger.info("Timer aplicado", extra={"timer_id": timer.id, "item": timer.item})
            store.mark(timer.id, TimerStatus.DONE)


async def runner(
    client: TuyaClient, store: TimerStore, clock: Callable[[], float] = time.time
) -> None:
    purged = store.purge_finished(clock() - RETENTION_SECONDS)
    if purged:
        logger.info("Timers terminados purgados", extra={"count": purged})

    pending_count = store.pending_count()
    if pending_count:
        logger.info("Timers pendientes recuperados del store", extra={"count": pending_count})

    while True:
        try:
            await run_due(client, store, clock())
        except Exception:
            # Si el loop muere, los apagados pendientes quedan colgados en silencio.
            logger.exception("Error en el loop del scheduler")
        await asyncio.sleep(TICK_SECONDS)
