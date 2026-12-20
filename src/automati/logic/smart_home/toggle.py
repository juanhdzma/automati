import logging
from dataclasses import dataclass

from .client import TuyaClient
from .devices import STATES, Device

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToggleResult:
    label: str
    previous_state: str | None
    state: str


async def _apply(
    client: TuyaClient, device: Device, on: bool, previous: str | None
) -> ToggleResult:
    await client.set_power(device, on)

    active_state, inactive_state = STATES[device.kind]
    result = ToggleResult(
        label=device.label,
        previous_state=previous,
        state=active_state if on else inactive_state,
    )
    logger.info(
        "Device aplicado",
        extra={
            "dev_id": device.dev_id,
            "previous_state": result.previous_state,
            "state": result.state,
        },
    )
    return result


async def set_power(client: TuyaClient, device: Device, on: bool) -> ToggleResult:
    async with client.lock(device):
        return await _apply(client, device, on, previous=None)


async def toggle(client: TuyaClient, device: Device) -> ToggleResult:
    async with client.lock(device):
        state = await client.get_state(device)
        active_state, _ = STATES[device.kind]
        return await _apply(client, device, on=state != active_state, previous=state)
