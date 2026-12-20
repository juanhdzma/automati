import ipaddress
import os
from dataclasses import dataclass

from .logic.smart_home.devices import DEVICES

DEFAULT_DB_PATH = "/data/automati.db"
MIN_API_KEY_LENGTH = 32
REQUIRED = (
    *(device.key_env for device in DEVICES.values()),
    "API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)


@dataclass(frozen=True)
class TvSettings:
    host: str | None
    certfile: str
    keyfile: str


@dataclass(frozen=True)
class Settings:
    api_key: str
    trusted_clients: tuple
    trusted_proxies: tuple
    tuya_keys: dict[str, str]
    telegram_bot_token: str
    telegram_chat_id: str
    db_path: str
    tv: TvSettings


def parse_networks(name: str) -> tuple:
    raw = os.getenv(name, "")
    items = [item.strip() for item in raw.split(",") if item.strip()]
    try:
        return tuple(ipaddress.ip_network(item, strict=False) for item in items)
    except ValueError as exc:
        raise RuntimeError(f"{name} is not a list of IPs or CIDR ranges: {exc}") from None


def load_allowed_hosts() -> tuple[str, ...]:
    return tuple(host.strip() for host in os.getenv("ALLOWED_HOSTS", "").split(",") if host.strip())


def load_db_path() -> str:
    return os.getenv("DB_PATH", DEFAULT_DB_PATH)


def load_tv_settings() -> TvSettings:
    data_dir = os.path.dirname(load_db_path())
    return TvSettings(
        host=os.getenv("TV_HOST") or None,
        certfile=os.path.join(data_dir, "tv-cert.pem"),
        keyfile=os.path.join(data_dir, "tv-key.pem"),
    )


def load_settings() -> Settings:
    env = {name: os.getenv(name) for name in REQUIRED}

    missing = [name for name, value in env.items() if not value]
    if missing:
        raise RuntimeError(f"Missing environment variables: {', '.join(missing)}")

    if len(env["API_KEY"]) < MIN_API_KEY_LENGTH:
        raise RuntimeError(f"API_KEY must have at least {MIN_API_KEY_LENGTH} characters")

    return Settings(
        api_key=env["API_KEY"],
        trusted_clients=parse_networks("TRUSTED_CLIENTS"),
        trusted_proxies=parse_networks("TRUSTED_PROXIES"),
        tuya_keys={device.dev_id: env[device.key_env] for device in DEVICES.values()},
        telegram_bot_token=env["TELEGRAM_BOT_TOKEN"],
        telegram_chat_id=env["TELEGRAM_CHAT_ID"],
        db_path=load_db_path(),
        tv=load_tv_settings(),
    )
