from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    SWITCH = "switch"
    COVER = "cover"


class State(StrEnum):
    ON = "on"
    OFF = "off"
    OPEN = "open"
    CLOSED = "closed"


STATES = {Kind.SWITCH: (State.ON, State.OFF), Kind.COVER: (State.OPEN, State.CLOSED)}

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
