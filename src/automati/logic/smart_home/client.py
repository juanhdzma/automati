import asyncio
import logging
from collections.abc import Callable
from typing import Any

import tinytuya

from .devices import DEVICES, STATES, Device, Kind, State
from .errors import DeviceUnavailable

logger = logging.getLogger(__name__)

SWITCH_DPS = "1"
COVER_POSITION_DPS = "3"
CONNECTION_TIMEOUT_SECONDS = 3
CONNECTION_RETRY_LIMIT = 1
CONNECTION_RETRY_DELAY_SECONDS = 1


class TuyaClient:
    def __init__(self, keys: dict[str, str]) -> None:
        self._keys = keys
        self._locks = {device.dev_id: asyncio.Lock() for device in DEVICES.values()}

    def lock(self, device: Device) -> asyncio.Lock:
        return self._locks[device.dev_id]

    async def get_state(self, device: Device) -> State:
        response = await asyncio.to_thread(self._run, device, lambda d: d.status())
        try:
            if device.kind is Kind.COVER:
                active = response["dps"][COVER_POSITION_DPS] > 0
            else:
                active = bool(response["dps"][SWITCH_DPS])
        except (KeyError, TypeError):
            raise DeviceUnavailable(f"'{device.label}' answered something unexpected") from None
        active_state, inactive_state = STATES[device.kind]
        return active_state if active else inactive_state

    async def set_power(self, device: Device, on: bool) -> None:
        if device.kind is Kind.COVER:
            await asyncio.to_thread(
                self._run, device, lambda d: d.set_value(1, "open" if on else "close")
            )
        else:
            await asyncio.to_thread(self._run, device, lambda d: d.set_status(on))

    # Each device accepts a single TCP connection: it is opened and closed on every command.
    def _run(self, device: Device, command: Callable[[tinytuya.OutletDevice], Any]) -> Any:
        tuya = tinytuya.OutletDevice(
            dev_id=device.dev_id,
            address=device.ip,
            local_key=self._keys[device.dev_id],
            version=device.version,
            connection_timeout=CONNECTION_TIMEOUT_SECONDS,
            connection_retry_limit=CONNECTION_RETRY_LIMIT,
            connection_retry_delay=CONNECTION_RETRY_DELAY_SECONDS,
        )
        try:
            response = command(tuya)
        except OSError as exc:
            logger.warning(
                "Device connection failed",
                extra={"dev_id": device.dev_id, "error": type(exc).__name__},
            )
            raise DeviceUnavailable(f"'{device.label}' is not responding") from None
        finally:
            tuya.close()
        # tinytuya does not raise when a device is offline: it returns a dict with "Error".
        if isinstance(response, dict) and "Error" in response:
            logger.warning(
                "Device answered with an error",
                extra={"dev_id": device.dev_id, "error": response["Error"]},
            )
            raise DeviceUnavailable(f"'{device.label}' is not responding")
        return response
