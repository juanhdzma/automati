import asyncio
import logging

from androidtvremote2 import AndroidTVRemote, CannotConnect, ConnectionClosed, InvalidAuth

from .devices import TV_LABEL, State
from .errors import DeviceUnavailable, InvalidDesiredState
from .toggle import ToggleResult

logger = logging.getLogger(__name__)

CLIENT_NAME = "automati"
CONNECT_TIMEOUT_SECONDS = 5
PRESS_SECONDS = 0.2
SETTLE_SECONDS = 1


class TvRemote:
    def __init__(self, host: str | None, certfile: str, keyfile: str) -> None:
        self._host = host
        self._certfile = certfile
        self._keyfile = keyfile
        self._lock = asyncio.Lock()

    async def toggle(self, desired: State | None = None) -> ToggleResult:
        if desired not in (None, State.ON, State.OFF):
            raise InvalidDesiredState(f"'{TV_LABEL}' accepts on or off, not {desired}")
        async with self._lock:
            return await self._press_power(desired)

    async def _press_power(self, desired: State | None) -> ToggleResult:
        if self._host is None:
            raise DeviceUnavailable(f"'{TV_LABEL}' has no TV_HOST configured")
        remote = AndroidTVRemote(CLIENT_NAME, self._certfile, self._keyfile, self._host)
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT_SECONDS):
                await remote.async_connect()
            current = self._read_state(remote)
            target = desired or (State.OFF if current == State.ON else State.ON)
            if target != current:
                # The Hisense ignores a short POWER from standby and drops a key sent right
                # before the connection closes: the press is simulated with start/end and
                # the connection stays open for a moment.
                remote.send_key_command("POWER", "START_LONG")
                await asyncio.sleep(PRESS_SECONDS)
                remote.send_key_command("POWER", "END_LONG")
                await asyncio.sleep(SETTLE_SECONDS)
        except InvalidAuth:
            raise DeviceUnavailable(
                f"'{TV_LABEL}' is not paired: run python -m automati.logic.smart_home.pair_tv"
            ) from None
        except (CannotConnect, ConnectionClosed, TimeoutError, OSError) as exc:
            raise DeviceUnavailable(
                f"'{TV_LABEL}' is not responding: {type(exc).__name__}"
            ) from None
        finally:
            remote.disconnect()

        result = ToggleResult(label=TV_LABEL, previous_state=current, state=target)
        logger.info(
            "Device applied",
            extra={
                "host": self._host,
                "previous_state": result.previous_state,
                "state": result.state,
            },
        )
        return result

    @staticmethod
    def _read_state(remote: AndroidTVRemote) -> State:
        # The library sets is_on from the same message that completes the connection.
        if remote.is_on is None:
            raise DeviceUnavailable(f"'{TV_LABEL}' does not report its state")
        return State.ON if remote.is_on else State.OFF
