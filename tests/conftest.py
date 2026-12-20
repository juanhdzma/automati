import pytest
from fastapi.testclient import TestClient

from automati.logic.smart_home.store import TimerStore
from automati.main import app
from automati.routers.smart_home import get_device_client
from fakes import API_KEY, TV_HOST, FakeClient, FakeOutlet, FakePairing, FakeRemote


@pytest.fixture(autouse=True)
def reset_fakes():
    for fake in (FakeRemote, FakeOutlet, FakePairing):
        fake.reset()
    yield
    for fake in (FakeRemote, FakeOutlet, FakePairing):
        fake.reset()


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("TRUSTED_CLIENTS", "TRUSTED_PROXIES", "ALLOWED_HOSTS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("API_KEY", API_KEY)
    monkeypatch.setenv("TUYA_KEY_FAN", "fake-fan-key")
    monkeypatch.setenv("TUYA_KEY_LIGHT", "fake-light-key")
    monkeypatch.setenv("TUYA_KEY_CURTAIN", "fake-curtain-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setenv("TV_HOST", TV_HOST)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "timers.db"))


@pytest.fixture
def client(env):
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["off"])
    try:
        with TestClient(app, headers={"X-API-Key": API_KEY}) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def db_path(tmp_path) -> str:
    return str(tmp_path / "timers.db")


@pytest.fixture
def store(db_path):
    timer_store = TimerStore(db_path)
    yield timer_store
    timer_store.close()
