from .client import TuyaClient
from .devices import DEVICES, TV_ITEM, State, ToggleResult
from .toggle import toggle
from .tv import TvRemote


async def toggle_item(
    item: str, desired: State | None, client: TuyaClient, tv_remote: TvRemote
) -> ToggleResult:
    if item == TV_ITEM:
        return await tv_remote.toggle(desired)
    return await toggle(client, DEVICES[item], desired)
