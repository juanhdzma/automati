from pydantic import BaseModel


class ErrorBody(BaseModel):
    detail: str


COMMON_ERRORS = {
    401: {"model": ErrorBody, "description": "Missing or invalid X-API-Key"},
    422: {"model": ErrorBody, "description": "Invalid parameters"},
}
DEVICE_UNAVAILABLE = {503: {"model": ErrorBody, "description": "The device is not responding"}}
TELEGRAM_FAILED = {502: {"model": ErrorBody, "description": "Telegram failed or rejected the message"}}
