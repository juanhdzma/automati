from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..logic.telegram.client import MAX_MESSAGE_LENGTH, TelegramClient
from .errors import TELEGRAM_FAILED

router = APIRouter(prefix="/telegram", tags=["telegram"])


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)


class MessageResponse(BaseModel):
    message_id: int


def get_telegram_client(request: Request) -> TelegramClient:
    return request.app.state.telegram_client


@router.post("/message", response_model=MessageResponse, responses=TELEGRAM_FAILED)
async def send_message(
    message: Message,
    client: TelegramClient = Depends(get_telegram_client),
) -> MessageResponse:
    """Manda un mensaje de texto al chat de Telegram configurado."""
    return MessageResponse(message_id=await client.send_message(message.text))
