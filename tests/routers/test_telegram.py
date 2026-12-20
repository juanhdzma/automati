from automati.logic.telegram.client import MAX_MESSAGE_LENGTH, TelegramError
from automati.main import app
from automati.routers.telegram import get_telegram_client
from fakes import FakeTelegram


def test_endpoint_sends_the_message(client):
    fake = FakeTelegram()
    app.dependency_overrides[get_telegram_client] = lambda: fake

    resp = client.post("/telegram/message", json={"text": "hola"})

    assert resp.status_code == 200
    assert resp.json() == {"message_id": 7}
    assert fake.sent == ["hola"]


def test_text_length_limits_are_inclusive(client):
    app.dependency_overrides[get_telegram_client] = lambda: FakeTelegram()

    assert client.post("/telegram/message", json={"text": ""}).status_code == 422
    assert client.post("/telegram/message", json={"text": "a"}).status_code == 200
    assert client.post("/telegram/message", json={"text": "a" * MAX_MESSAGE_LENGTH}).status_code == 200
    assert client.post("/telegram/message", json={"text": "a" * (MAX_MESSAGE_LENGTH + 1)}).status_code == 422


def test_telegram_failure_is_502(client):
    app.dependency_overrides[get_telegram_client] = lambda: FakeTelegram(
        TelegramError("ConnectError")
    )

    resp = client.post("/telegram/message", json={"text": "hola"})

    assert resp.status_code == 502
    assert resp.json() == {"detail": "Telegram no respondio: ConnectError"}
