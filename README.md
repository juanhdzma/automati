<div align="center">

# Automati

**A general-purpose HTTP API for my personal automations.**

<img src="https://cdn.simpleicons.org/python" height="14" alt=""> Python &nbsp;·&nbsp; <img src="https://cdn.simpleicons.org/fastapi" height="14" alt=""> FastAPI &nbsp;·&nbsp; <img src="https://cdn.simpleicons.org/sqlite" height="14" alt=""> SQLite &nbsp;·&nbsp; <img src="https://cdn.simpleicons.org/docker" height="14" alt=""> Docker &nbsp;·&nbsp; <img src="https://cdn.simpleicons.org/telegram" height="14" alt=""> Telegram

</div>

**The problem:** small automations end up as loose scripts, each with its own copy of the setup and its own place to run. Toggling a device, sending myself a message or scheduling a turn-off each needed something to call, and there was no single place for it.

**What Automati does:** it puts every automation behind one HTTP API that iPhone Shortcuts or anything else on the network can call. Each automation is a section with its own router and logic: today the house (lights, fan, curtain and TV, controlled directly on the LAN, with timers) and Telegram messages. A new automation is a new section next to the others, without touching the existing ones.

**Who it's for:** me. It is wired to my own devices, accounts and habits. Take it as a starting point for your own, not as something to install as-is.

> [!WARNING]
> Every endpoint except `/health` needs the shared `X-API-Key` header, but the service is still built for a trusted home network, not the internet. Details in [Security](#security).

[Features](#features) · [How do I…](#how-do-i) · [Running](#running) · [Configuration](#configuration) · [Documentation](#documentation) · [Security](#security) · [License](LICENSE)

## Features

**Smart home**

- Toggle the light, fan, curtain and TV with one request
- Turn a switch on now and off after N seconds
- Get a 503 in seconds when a device is offline, never a silent no-op

```bash
curl -X POST -H "X-API-Key: $API_KEY" 'http://automati:8000/smart-home/toggle?item=fan'
# {"item": "fan", "label": "Ventilador", "previous_state": "off", "state": "on"}

curl -X POST -H "X-API-Key: $API_KEY" 'http://automati:8000/smart-home/timer?item=fan&seconds=1800'
# {"item": "fan", "label": "Ventilador", "state": "on", "off_in_seconds": 1800}
```

`item` is `light`, `fan`, `curtain` or `tv` for toggle, and only the switches (`light`, `fan`) for timer. Toggle flips the current state; add `state=on|off` (`open|closed` for the curtain) to set it instead, which is safe to repeat: a device already in that state gets no command. `seconds` goes from 1 to 86400. Errors, always as `{"detail": "..."}`: `401` for a missing or wrong key, `422` for an unknown item, a state the device doesn't have or out-of-range seconds, `503` when the device doesn't answer, answers something unexpected, has the wrong key, or (the TV) has no `TV_HOST`, isn't paired or ignores POWER twice (`did not turn on`), and `413` for a body over 16 KiB. The `503` detail never includes the raw device error; it goes to the logs.

**Telegram**

- Send a text message to one fixed chat
- The chat comes from `TELEGRAM_CHAT_ID`, never from the request

```bash
curl -X POST http://automati:8000/telegram/message -H "X-API-Key: $API_KEY" -H 'Content-Type: application/json' -d '{"text": "hola"}'
# {"message_id": 7}
```

`text` must be 1 to 4096 characters (`422` otherwise); `502` when Telegram fails, rejects the message or answers something unexpected.

`GET /health` is the container healthcheck: it needs no key, never touches devices, and answers 503 if the scheduler task died. There is no Swagger UI; the contract is described here.

## How do I…

### Toggle a device from the iPhone
Create a Shortcut with a "Get contents of URL" action, method `POST`, URL `http://automati:8000/smart-home/toggle?item=light`. Show `state` from the response to see where it ended up.

### Leave the fan on for a while
`POST /smart-home/timer?item=fan&seconds=1800`. The fan turns on now and off in 30 minutes, even if the container restarts in between. A new timer for the same item replaces the pending one, and finished timers are purged after 30 days. There is no cancel: turning it off by hand early is fine, the scheduled off is a no-op.

### Pair the TV
With the container running, `docker exec -it automati python -m automati.logic.smart_home.pair_tv`, then type the code the TV shows. Once is enough. More in [Deployment](docs/DEPLOYMENT.md#tv-pairing).

### Update a key after re-pairing a Tuya device
Re-pairing changes the local key: copy the new `key` into its `TUYA_KEY_*` variable and redeploy. Steps in [Deployment](docs/DEPLOYMENT.md#tuya-local-keys).

## Running

| I want to… | Run |
|---|---|
| Try it | `docker run --env-file .env -v db:/data -p 127.0.0.1:8000:8000 ghcr.io/juanhdzma/automati:latest` |
| Work on the code | `pip install -r requirements.txt --group dev && pytest tests -q`, details in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) |
| Deploy | A Portainer stack with `docker-compose.yml`, in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |

## Configuration

Copy `.env.example` to `.env`, which documents every variable. With `docker run --env-file` do not wrap values in quotes; in a Portainer `stack.env` do (see [Deployment](docs/DEPLOYMENT.md#environment)). The service refuses to start if a required one is missing.

| Variable | Required | Meaning |
|---|---|---|
| `API_KEY` | Yes | Shared secret for the `X-API-Key` header, at least 32 characters |
| `TUYA_KEY_FAN`, `TUYA_KEY_LIGHT`, `TUYA_KEY_CURTAIN` | Yes | Local key of each Tuya device |
| `TELEGRAM_BOT_TOKEN` | Yes | From @BotFather |
| `TELEGRAM_CHAT_ID` | Yes | The only chat that receives messages; it must have sent `/start` to the bot |
| `TRUSTED_CLIENTS` | No | IPs or CIDR ranges allowed to call `/smart-home` without the key when they send `X-Client: widget` |
| `TRUSTED_PROXIES` | No | Reverse proxy addresses whose `X-Real-IP` is believed, so `TRUSTED_CLIENTS` sees the real client |
| `ALLOWED_HOSTS` | No | `Host` values the API answers to, comma separated; empty disables the check and `localhost` is always allowed |
| `TV_HOST` | No | TV IP; without it, `item=tv` answers 503 |
| `DB_PATH` | No | Timers database, default `/data/automati.db` (the compose file passes it); the TV certificate is stored in the same directory |

Device IDs, IPs and protocol versions are not configuration: they live in `src/automati/logic/smart_home/devices.py`.

## Documentation

| Doc | Read it when |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | You want to know how it works and why it's built this way |
| [Deployment](docs/DEPLOYMENT.md) | You're running it on a server, getting keys or upgrading |
| [Development](docs/DEVELOPMENT.md) | You're changing code: setup, tests, conventions |

## Security

Automati is built for a trusted home network, not the internet.

- **Trusted clients.** A widget app cannot hold a key, so `TRUSTED_CLIENTS` lets chosen addresses call `/smart-home` (never Telegram) with just the `X-Client: widget` header. Anyone using one of those addresses controls the devices, and `TRUSTED_PROXIES` should list only the reverse proxy's own /32: any other peer in that range could claim a trusted address. Use a fixed LAN address for the phone, never a VPN range. Details in [Deployment](docs/DEPLOYMENT.md#trusted-proxies-and-clients).
- **One shared key, no users, no rate limiting.** Every endpoint except `/health` needs `X-API-Key`; without it nothing reaches a device or Telegram, which also stops a web page in a browser on the LAN from firing requests. Anyone who has the key can call every automation, and it stops being acceptable the moment the network has internet ingress.
- **The compose file publishes no ports and joins no network.** Whoever deploys it attaches it to an internal network on purpose.
- **The local keys control the devices** from any machine on the LAN. They live only in env vars, never in the repo, tests or examples. A leaked key is rotated by re-pairing the device.
- **The Telegram chat is fixed.** A `chat_id` parameter would let anyone use the bot against any chat.

The `docker run` command above binds to localhost on purpose; publishing the port on every interface exposes the API to the whole network. For remote access, use a VPN such as Tailscale or WireGuard instead of exposing the container.

The application logs are one JSON object per line, with the structured fields (`timer_id`, `dev_id`, `state`) as keys and the time in UTC. The Telegram bot token is redacted from them. uvicorn prints its own startup and access lines as plain text.

---

AGPL-3.0 · [LICENSE](LICENSE)
