import asyncio
import logging
from collections.abc import Callable
from typing import Any

import tinytuya

from .devices import DEVICES, STATES, Device, Kind, State
from .errors import DeviceUnavailable

logger = logging.getLogger(__name__)


class TuyaClient:
    def __init__(self, keys: dict[str, str]) -> None:
        self._keys = {DEVICES[item].dev_id: key for item, key in keys.items()}
        self._locks = {device.dev_id: asyncio.Lock() for device in DEVICES.values()}

    def lock(self, device: Device) -> asyncio.Lock:
        return self._locks[device.dev_id]

    async def get_state(self, device: Device) -> State:
        response = await asyncio.to_thread(self._run, device, lambda d: d.status())
        try:
            if device.kind is Kind.COVER:
                active = response["dps"]["3"] > 0
            else:
                active = bool(response["dps"]["1"])
        except (KeyError, TypeError):
            raise DeviceUnavailable(f"'{device.label}' respondio algo inesperado") from None
        active_state, inactive_state = STATES[device.kind]
        return active_state if active else inactive_state

    async def set_power(self, device: Device, on: bool) -> None:
        if device.kind is Kind.COVER:
            await asyncio.to_thread(
                self._run, device, lambda d: d.set_value(1, "open" if on else "close")
            )
        else:
            await asyncio.to_thread(self._run, device, lambda d: d.set_status(on))

    # Cada device acepta una sola conexion TCP: se abre y se cierra en cada comando.
    def _run(self, device: Device, command: Callable[[tinytuya.OutletDevice], Any]) -> Any:
        tuya = tinytuya.OutletDevice(
            dev_id=device.dev_id,
            address=device.ip,
            local_key=self._keys[device.dev_id],
            version=device.version,
            connection_timeout=3,
            connection_retry_limit=1,
            connection_retry_delay=1,
        )
        try:
            response = command(tuya)
        finally:
            tuya.close()
        # tinytuya no lanza si el device esta offline: devuelve un dict con "Error".
        if isinstance(response, dict) and "Error" in response:
            logger.warning(
                "Device respondio con error",
                extra={"dev_id": device.dev_id, "error": response["Error"]},
            )
            raise DeviceUnavailable(f"'{device.label}' no responde")
        return response
