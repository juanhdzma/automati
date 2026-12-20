import logging
from dataclasses import dataclass

from .client import TuyaClient
from .devices import STATES, Device, State
from .errors import InvalidDesiredState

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
        "Device applied",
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


async def toggle(
    client: TuyaClient, device: Device, desired: State | None = None
) -> ToggleResult:
    active_state, inactive_state = STATES[device.kind]
    if desired is not None and desired not in (active_state, inactive_state):
        raise InvalidDesiredState(
            f"'{device.label}' accepts {active_state} or {inactive_state}, not {desired}"
        )

    async with client.lock(device):
        current = await client.get_state(device)
        target = desired or (inactive_state if current == active_state else active_state)
        if target == current:
            logger.info(
                "Device already in the requested state",
                extra={"dev_id": device.dev_id, "state": current},
            )
            return ToggleResult(label=device.label, previous_state=current, state=current)
        return await _apply(client, device, on=target == active_state, previous=current)
