import logging

from .client import TuyaClient
from .devices import STATES, Device, State, ToggleResult, resolve_target, validate_desired

logger = logging.getLogger(__name__)


def log_applied(result: ToggleResult, **device_info: str) -> None:
    logger.info(
        "Device applied",
        extra={**device_info, "previous_state": result.previous_state, "state": result.state},
    )


async def _apply(
    client: TuyaClient, device: Device, on: bool, previous: State | None
) -> ToggleResult:
    await client.set_power(device, on)

    active_state, inactive_state = STATES[device.kind]
    result = ToggleResult(
        label=device.label,
        previous_state=previous,
        state=active_state if on else inactive_state,
    )
    log_applied(result, dev_id=device.dev_id)
    return result


async def set_power_locked(client: TuyaClient, device: Device, on: bool) -> ToggleResult:
    async with client.lock(device):
        return await _apply(client, device, on, previous=None)


async def toggle(
    client: TuyaClient, device: Device, desired: State | None = None
) -> ToggleResult:
    validate_desired(device.kind, device.label, desired)

    async with client.lock(device):
        current = await client.get_state(device)
        target = resolve_target(device.kind, device.label, current, desired)
        if target == current:
            logger.info(
                "Device already in the requested state",
                extra={"dev_id": device.dev_id, "state": current},
            )
            return ToggleResult(label=device.label, previous_state=current, state=current)
        return await _apply(
            client, device, on=target == STATES[device.kind][0], previous=current
        )
