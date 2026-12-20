import pytest

from automati.logic.smart_home.devices import (
    ITEMS,
    TIMER_ITEMS,
    Kind,
    State,
    resolve_target,
    validate_desired,
)
from automati.logic.smart_home.errors import InvalidDesiredState


@pytest.mark.parametrize(
    ("kind", "current", "desired", "target"),
    [
        (Kind.SWITCH, State.ON, None, State.OFF),
        (Kind.SWITCH, State.OFF, None, State.ON),
        (Kind.COVER, State.OPEN, None, State.CLOSED),
        (Kind.COVER, State.CLOSED, None, State.OPEN),
        (Kind.SWITCH, State.ON, State.ON, State.ON),
        (Kind.SWITCH, State.ON, State.OFF, State.OFF),
        (Kind.COVER, State.CLOSED, State.CLOSED, State.CLOSED),
        (Kind.COVER, State.OPEN, State.CLOSED, State.CLOSED),
    ],
)
def test_resolve_target(kind, current, desired, target):
    assert resolve_target(kind, "X", current, desired) == target


@pytest.mark.parametrize(
    ("kind", "desired", "message"),
    [
        (Kind.SWITCH, State.OPEN, "'X' accepts on or off, not open"),
        (Kind.SWITCH, State.CLOSED, "'X' accepts on or off, not closed"),
        (Kind.COVER, State.ON, "'X' accepts open or closed, not on"),
        (Kind.COVER, State.OFF, "'X' accepts open or closed, not off"),
    ],
)
def test_a_state_of_another_kind_is_rejected(kind, desired, message):
    with pytest.raises(InvalidDesiredState) as exc_info:
        validate_desired(kind, "X", desired)
    assert str(exc_info.value) == message
    with pytest.raises(InvalidDesiredState):
        resolve_target(kind, "X", State.ON, desired)


def test_no_desired_state_is_always_valid():
    validate_desired(Kind.SWITCH, "X", None)
    validate_desired(Kind.COVER, "X", None)


def test_only_the_switches_accept_a_timer():
    assert TIMER_ITEMS == ("light", "fan")


def test_the_tv_is_an_item_but_not_a_device_with_a_timer():
    assert set(ITEMS) == {"light", "fan", "curtain", "tv"}
