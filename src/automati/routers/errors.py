from pydantic import BaseModel


class ErrorBody(BaseModel):
    detail: str


DEVICE_UNAVAILABLE = {503: {"model": ErrorBody, "description": "El device no responde"}}
TELEGRAM_FAILED = {502: {"model": ErrorBody, "description": "Telegram fallo o rechazo el mensaje"}}
