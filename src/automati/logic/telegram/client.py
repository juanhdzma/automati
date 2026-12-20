import logging

import httpx2

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 4096


class TelegramError(Exception):
    pass


def build_http_client(bot_token: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        base_url=f"https://api.telegram.org/bot{bot_token}", timeout=15.0
    )


class TelegramClient:
    def __init__(self, http: httpx2.AsyncClient, chat_id: str) -> None:
        self._http = http
        self._chat_id = chat_id

    async def send_message(self, text: str) -> int:
        try:
            resp = await self._http.post(
                "/sendMessage", json={"chat_id": self._chat_id, "text": text}
            )
        except httpx2.HTTPError as exc:
            # El mensaje de httpx2 trae la URL, que lleva el token del bot: no se propaga.
            raise TelegramError(type(exc).__name__) from None
        if not resp.is_success:
            logger.warning(
                "Telegram rechazo el mensaje",
                extra={"status": resp.status_code, "body": resp.text[:200]},
            )
            raise TelegramError(f"HTTP {resp.status_code}")

        try:
            message_id = resp.json()["result"]["message_id"]
        except (ValueError, KeyError, TypeError):
            raise TelegramError("respuesta inesperada") from None
        logger.info("Mensaje enviado a Telegram", extra={"message_id": message_id})
        return message_id
