import pytest
from fastapi.testclient import TestClient

from automati.main import app
from automati.routers.smart_home import get_device_client
from fakes import FakeClient


API_KEY = "test-api-key-0123456789abcdefghij"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("API_KEY", API_KEY)
    monkeypatch.setenv("TUYA_KEY_FAN", "fake-fan-key")
    monkeypatch.setenv("TUYA_KEY_LIGHT", "fake-light-key")
    monkeypatch.setenv("TUYA_KEY_CURTAIN", "fake-curtain-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setenv("TV_HOST", "192.0.2.10")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "timers.db"))


@pytest.fixture
def client(env):
    app.dependency_overrides[get_device_client] = lambda: FakeClient(["off"])
    with TestClient(app, headers={"X-API-Key": API_KEY}) as test_client:
        yield test_client
    app.dependency_overrides.clear()
