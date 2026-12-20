import asyncio
import time

from automati.logic.smart_home.errors import DeviceUnavailable
from automati.logic.smart_home.store import Timer, TimerStore
from automati.logic.telegram.client import TelegramError

API_KEY = "test-api-key-0123456789abcdefghij"
TV_HOST = "192.0.2.10"
CLIENT_IP = "192.0.2.7"


def get_timer(store: TimerStore, timer_id: str) -> Timer | None:
    row = store._db.execute("SELECT * FROM timers WHERE id = ?", (timer_id,)).fetchone()
    return Timer(**dict(row)) if row else None


def pending_timers(store: TimerStore) -> list[Timer]:
    rows = store._db.execute(
        "SELECT * FROM timers WHERE status = 'pending' ORDER BY run_at"
    ).fetchall()
    return [Timer(**dict(row)) for row in rows]


class FakeClient:
    """Tuya client double. The last state in `states` repeats once the list runs out."""

    def __init__(self, states: list[str], unavailable: set[str] | None = None):
        self._states = list(states)
        self._unavailable = unavailable or set()
        self._lock = asyncio.Lock()
        self.calls: list[tuple] = []

    def lock(self, device) -> asyncio.Lock:
        return self._lock

    async def get_state(self, device) -> str:
        await asyncio.sleep(0)
        state = self._states.pop(0) if len(self._states) > 1 else self._states[0]
        self.calls.append(("get_state", device.dev_id))
        self._raise_if_offline(device, state)
        return state

    async def set_power(self, device, on: bool) -> None:
        await asyncio.sleep(0)
        self._raise_if_offline(device, self._states[0])
        self.calls.append(("set_power", device.dev_id, on))

    def _raise_if_offline(self, device, state: str) -> None:
        if state == "unavailable" or device.dev_id in self._unavailable:
            raise DeviceUnavailable(f"'{device.label}' is not responding")


class FakeOutlet:
    response: dict = {}
    instances: list["FakeOutlet"] = []

    @classmethod
    def reset(cls):
        cls.response = {}
        cls.instances = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.calls: list[tuple] = []
        self.closed = False
        FakeOutlet.instances.append(self)

    def status(self):
        self.calls.append(("status",))
        return FakeOutlet.response

    def set_status(self, on):
        self.calls.append(("set_status", on))
        return FakeOutlet.response

    def set_value(self, index, value):
        self.calls.append(("set_value", index, value))
        return FakeOutlet.response

    def close(self):
        self.closed = True


class FakeRemote:
    is_on: bool = False
    connect_error: Exception | None = None
    connect_delay: float = 0
    instances: list["FakeRemote"] = []
    events: list[str] = []
    ignored_presses: int = 0

    @classmethod
    def reset(cls):
        cls.is_on = False
        cls.connect_error = None
        cls.connect_delay = 0
        cls.instances = []
        cls.events = []
        cls.ignored_presses = 0

    def __init__(self, client_name, certfile, keyfile, host):
        self.args = (client_name, certfile, keyfile, host)
        self.keys: list[tuple[str, str]] = []
        self.key_times: list[tuple[str, float]] = []
        self.callbacks = []
        self.ignored = FakeRemote.ignored_presses
        self.disconnected = False
        FakeRemote.instances.append(self)

    async def async_connect(self):
        FakeRemote.events.append("connect")
        if FakeRemote.connect_delay:
            await asyncio.sleep(FakeRemote.connect_delay)
        if FakeRemote.connect_error:
            raise FakeRemote.connect_error

    def add_is_on_updated_callback(self, callback):
        self.callbacks.append(callback)

    def send_key_command(self, key, direction):
        self.keys.append((key, direction))
        self.key_times.append((direction, time.monotonic()))
        if direction != "END_LONG":
            return
        if self.ignored:
            self.ignored -= 1
        else:
            self.is_on = not self.is_on
        for callback in self.callbacks:
            callback(self.is_on)

    def disconnect(self):
        FakeRemote.events.append("disconnect")
        self.disconnected = True


class FakePairing:
    calls: list[tuple] = []

    @classmethod
    def reset(cls):
        cls.calls = []

    def __init__(self, client_name, certfile, keyfile, host):
        FakePairing.calls = [("init", client_name, certfile, keyfile, host)]

    async def async_generate_cert_if_missing(self):
        FakePairing.calls.append(("cert",))

    async def async_start_pairing(self):
        FakePairing.calls.append(("start",))

    async def async_finish_pairing(self, code):
        FakePairing.calls.append(("finish", code))


class FakeTelegram:
    def __init__(self, error: TelegramError | None = None):
        self.error = error
        self.sent: list[str] = []

    async def send_message(self, text: str) -> int:
        if self.error:
            raise self.error
        self.sent.append(text)
        return 7
