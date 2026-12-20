from .client import TuyaClient
from .devices import DEVICES, TV_ITEM
from .toggle import ToggleResult, toggle
from .tv import TvRemote


async def toggle_item(item: str, client: TuyaClient, tv_remote: TvRemote) -> ToggleResult:
    if item == TV_ITEM:
        return await tv_remote.toggle()
    return await toggle(client, DEVICES[item])
