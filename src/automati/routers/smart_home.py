from enum import Enum

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from ..logic.smart_home import service
from ..logic.smart_home.client import TuyaClient
from ..logic.smart_home.devices import ITEMS, TIMER_ITEMS, State
from ..logic.smart_home.schedule import MAX_TIMER_SECONDS, start_timer
from ..logic.smart_home.store import TimerStore
from ..logic.smart_home.tv import TvRemote
from .auth import require_api_key
from .errors import COMMON_ERRORS, DEVICE_UNAVAILABLE

router = APIRouter(
    prefix="/smart-home",
    tags=["smart-home"],
    dependencies=[Depends(require_api_key)],
    responses=COMMON_ERRORS,
)

Item = Enum("Item", {k: k for k in ITEMS}, type=str)
TimerItem = Enum("TimerItem", {k: k for k in TIMER_ITEMS}, type=str)


class ToggleResponse(BaseModel):
    item: Item
    label: str
    previous_state: State
    state: State


class TimerResponse(BaseModel):
    item: TimerItem
    label: str
    state: State
    off_in_seconds: int


def get_device_client(request: Request) -> TuyaClient:
    return request.app.state.device_client


def get_tv_remote(request: Request) -> TvRemote:
    return request.app.state.tv_remote


def get_timer_store(request: Request) -> TimerStore:
    return request.app.state.timer_store


@router.post("/toggle", response_model=ToggleResponse, responses=DEVICE_UNAVAILABLE)
async def toggle_item(
    item: Item,
    state: State | None = Query(
        default=None, description="Desired state. Without it the current state is flipped"
    ),
    client: TuyaClient = Depends(get_device_client),
    tv_remote: TvRemote = Depends(get_tv_remote),
) -> ToggleResponse:
    """Flips a device, or sets it to a state: `POST /smart-home/toggle?item=light&state=on`."""
    result = await service.toggle_item(item.value, state, client, tv_remote)

    return ToggleResponse(
        item=item.value,
        label=result.label,
        previous_state=result.previous_state,
        state=result.state,
    )


@router.post("/timer", response_model=TimerResponse, responses=DEVICE_UNAVAILABLE)
async def timer_item(
    item: TimerItem,
    seconds: int = Query(gt=0, le=MAX_TIMER_SECONDS, description="How long it stays on, in seconds"),
    client: TuyaClient = Depends(get_device_client),
    store: TimerStore = Depends(get_timer_store),
) -> TimerResponse:
    """Turns a device on and off again later: `POST /smart-home/timer?item=fan&seconds=1800`."""
    result = await start_timer(client, store, item.value, seconds)

    return TimerResponse(
        item=item.value,
        label=result.label,
        state=result.state,
        off_in_seconds=seconds,
    )
