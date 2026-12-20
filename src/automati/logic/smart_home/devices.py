from dataclasses import dataclass
from enum import StrEnum

from .errors import InvalidDesiredState


class Kind(StrEnum):
    SWITCH = "switch"
    COVER = "cover"


class State(StrEnum):
    ON = "on"
    OFF = "off"
    OPEN = "open"
    CLOSED = "closed"


STATES = {Kind.SWITCH: (State.ON, State.OFF), Kind.COVER: (State.OPEN, State.CLOSED)}



@dataclass(frozen=True)
class ToggleResult:
    label: str
    previous_state: State | None
    state: State


def validate_desired(kind: Kind, label: str, desired: State | None) -> None:
    active_state, inactive_state = STATES[kind]
    if desired is not None and desired not in (active_state, inactive_state):
        raise InvalidDesiredState(
            f"'{label}' accepts {active_state} or {inactive_state}, not {desired}"
        )


def resolve_target(kind: Kind, label: str, current: State, desired: State | None) -> State:
    validate_desired(kind, label, desired)
    if desired is not None:
        return desired
    active_state, inactive_state = STATES[kind]
    return inactive_state if current == active_state else active_state


TV_ITEM = "tv"
TV_LABEL = "TV"


@dataclass(frozen=True)
class Device:
    dev_id: str
    ip: str
    version: float
    kind: Kind
    label: str
    key_env: str


DEVICES: dict[str, Device] = {
    "light": Device(
        dev_id="eb4662df2d5ce92267nfgi",
        ip="192.168.78.4",
        version=3.4,
        kind=Kind.SWITCH,
        label="Luz",
        key_env="TUYA_KEY_LIGHT",
    ),
    "fan": Device(
        dev_id="eb96bf610504ba299ef0ty",
        ip="192.168.78.2",
        version=3.5,
        kind=Kind.SWITCH,
        label="Ventilador",
        key_env="TUYA_KEY_FAN",
    ),
    "curtain": Device(
        dev_id="ebc63f8e72bd985670oq9c",
        ip="192.168.78.3",
        version=3.4,
        kind=Kind.COVER,
        label="Cortina",
        key_env="TUYA_KEY_CURTAIN",
    ),
}

ITEMS = (*DEVICES, TV_ITEM)
TIMER_ITEMS = tuple(item for item, device in DEVICES.items() if device.kind is Kind.SWITCH)
