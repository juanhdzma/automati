from automati.logic.telegram.client import TelegramError
from automati.main import MAX_BODY_BYTES, app
from automati.routers.telegram import get_telegram_client
from fakes import FakeTelegram


def test_endpoint_sends_the_message(client):
    fake = FakeTelegram()
    app.dependency_overrides[get_telegram_client] = lambda: fake

    resp = client.post("/telegram/message", json={"text": "hola"})

    assert resp.status_code == 200
    assert resp.json() == {"message_id": 7}
    assert fake.sent == ["hola"]


def test_the_whole_text_is_sent(client):
    fake = FakeTelegram()
    app.dependency_overrides[get_telegram_client] = lambda: fake
    text = "a long message that must not be cut anywhere " * 20

    client.post("/telegram/message", json={"text": text})

    assert fake.sent == [text]


def test_text_length_limits_are_inclusive(client):
    app.dependency_overrides[get_telegram_client] = lambda: FakeTelegram()

    assert client.post("/telegram/message", json={"text": ""}).status_code == 422
    assert client.post("/telegram/message", json={"text": "a"}).status_code == 200
    assert client.post("/telegram/message", json={"text": "a" * 4096}).status_code == 200
    assert client.post("/telegram/message", json={"text": "a" * 4097}).status_code == 422


def test_telegram_failure_is_502(client):
    app.dependency_overrides[get_telegram_client] = lambda: FakeTelegram(
        TelegramError("ConnectError")
    )

    resp = client.post("/telegram/message", json={"text": "hola"})

    assert resp.status_code == 502
    assert resp.json() == {"detail": "Telegram did not respond: ConnectError"}


def test_a_body_over_the_limit_is_413(client):
    app.dependency_overrides[get_telegram_client] = lambda: FakeTelegram()

    resp = client.post("/telegram/message", json={"text": "a" * (MAX_BODY_BYTES + 1)})

    assert resp.status_code == 413
