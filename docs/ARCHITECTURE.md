# Architecture

Automati is a single FastAPI process that hosts unrelated personal automations as sections: `smart_home` and `telegram` today. Each section is a router in `routers/` plus a package in `logic/`, and a new automation is added as a new section without touching the others. Smart home also runs a background scheduler task for timers. The boundary that matters most is between routers and logic: routers validate and format, and only `logic/` talks to devices or external APIs.

## System context

iPhone Shortcuts call the API over the home network. The container runs on the home server and needs a route to the LAN where the devices live:

- **Tuya devices** (fan plug, light switch, curtain motor): local protocol on TCP 6668, AES-encrypted with each device's local key. No cloud, no Home Assistant.
- **TV** (Hisense, Google TV): Android TV Remote protocol on 6466 (commands) and 6467 (pairing), authenticated with a client certificate.
- **Telegram Bot API**: outbound HTTPS, only for `POST /telegram/message`.

When a device doesn't answer, the request fails with 503 in a few seconds instead of hanging. When Telegram fails, the request fails with 502. `/health` touches neither device nor Telegram, so a dead device never marks the container unhealthy; it answers 503 only when the scheduler task has died, since pending turn-offs would then never run.

Clients reach the API through a reverse proxy (Nginx Proxy Manager) or, for the allowlisted widget phone, through the same proxy with `X-Client: widget` instead of the key. See [Security](../README.md#security) and [Deployment](DEPLOYMENT.md#environment).

## Layer map and dependency rule

| Layer | Lives in | May depend on |
|---|---|---|
| HTTP | `src/automati/routers/` (`auth.py` is an ASGI middleware, not a router) | logic, FastAPI |
| Device control | `src/automati/logic/smart_home/service.py`, `toggle.py`, `schedule.py`, with the shared rules in `devices.py` (`validate_desired`, `resolve_target`) | transports, store |
| Transports | `logic/smart_home/client.py` (tinytuya), `logic/smart_home/tv.py` (androidtvremote2), `logic/telegram/client.py` (httpx2) | the device or API they wrap |
| Persistence | `logic/smart_home/store.py` | sqlite3 |
| Wiring | `main.py`, `config.py`, `logging_config.py` | everything; builds the clients from env vars |

Routers never talk to devices and never compute anything, so every behavior is testable with a fake transport and no network.

## Project structure

```
src/automati/
  main.py                  App, lifespan (clients, scheduler task), error handlers, /health, body size limit, optional host check
  config.py                Settings from env vars; fails at boot if one is missing or API_KEY is under 32 characters
  logging_config.py        JSON log formatter and the filter that redacts the Telegram token
  routers/                 smart_home, telegram; auth.py is the middleware that checks the API key (or a trusted client) before the body is read
  logic/smart_home/
    devices.py             Registry: item -> dev_id, IP, protocol version, kind, key variable; states; validate_desired and resolve_target, shared by Tuya and TV
    errors.py              DeviceUnavailable (503), InvalidDesiredState (422)
    client.py              TuyaClient: one TCP connection per command, one lock per device
    service.py             Dispatches an item to the TV or to a Tuya device
    toggle.py              Read state, then switch under the device lock; ToggleResult
    tv.py                  TvRemote: POWER as START_LONG/END_LONG, waits for the new state, one toggle at a time
    pair_tv.py             One-off TV pairing: python -m automati.logic.smart_home.pair_tv
    schedule.py            Timers: on now, off later; scheduler loop and hourly purge
    store.py               SQLite timers table and schema migrations
  logic/telegram/
    client.py              sendMessage against the Bot API
tests/                     Mirrors src/; fakes.py has a double for every transport, no network
```

## Data and storage

One SQLite table, `timers`, at `DB_PATH`. Each row is a scheduled turn-off with `status` `pending`, `done`, `failed`, `expired` or `superseded`. The scheduler polls every 10 seconds for pending rows whose `run_at` has passed, and every hour deletes finished rows older than 30 days (`RETENTION_SECONDS`).

The schema is versioned with `PRAGMA user_version`: `MIGRATIONS` in `store.py` is an ordered list of scripts, each applied once inside a transaction when the store opens. A schema change is a new entry at the end, never an edit to an old one.

The TV pairing certificate (`tv-cert.pem`, `tv-key.pem`) sits in the same directory as `DB_PATH`, so both live on the `/data` volume and survive redeploys.

## Glossary

| In code | Meaning |
|---|---|
| `item` | Public name of a device in the API: `light`, `fan`, `curtain`, `tv`. |
| `dev_id` | Tuya device ID. |
| `kind` | `switch` (on/off) or `cover` (open/close). Decides the command and which states exist. |
| Local key | Per-device AES key for the Tuya local protocol. Changes when the device is re-paired. |
| DP | Tuya data point. Switches use DP `1` (bool). The curtain uses DP `1` for the command and DP `3` for the position (100 open, 0 closed). |

Code, logs and error messages are in English. The device `label` returned by the API (Luz, Ventilador, Cortina) is data shown by the Shortcuts and stays in Spanish.

## Decision log

| Decision | Why | Trade-off |
|---|---|---|
| Control devices directly on the LAN instead of through Home Assistant | Home Assistant was heavy and buggy, and it was the only reason the devices went through a middleman. | Keys live in env vars, IPs and protocol versions are hardcoded in `devices.py`, and re-pairing a device means fetching its key again. |
| Open and close a TCP connection on every Tuya command | Each Tuya device accepts a single TCP connection at a time; a persistent one would lock out every other client, including the Smart Life app. | A toggle opens two connections (read, then write), about 0.1 to 1 s total. |
| Short Tuya timeouts: 3 s, one retry | tinytuya's defaults take close to a minute to give up on an offline device. | A device on flaky Wi-Fi can return a 503 that a longer wait would have avoided. |
| Read the state before every command, and stop if the device doesn't answer | Under Home Assistant, a 200 did not mean the device received anything. Reading first turns "no answer" into an explicit 503. | One extra round trip per toggle. |
| tinytuya's `"Error"` dict becomes `DeviceUnavailable` | tinytuya doesn't raise when a device is offline; it returns a dict with `"Error"`. | Every response is checked in one place, `TuyaClient._run`. The raw error goes to the logs, not to the HTTP client. |
| One lock per device around read-then-write | A double tap or a toggle landing on the scheduler tick would open two connections to a device that accepts one, or read the same state twice. | Concurrent requests for one device wait for each other. |
| Curtain state comes from the position DP, not the motor state | DP `3` is the only real position; DP `7` only says the last direction. | DP `3` updates only when the motor finishes (about 25 s), so a second toggle during travel repeats the same command. |
| TV POWER is sent as START_LONG, a 0.2 s wait and END_LONG, then the new state is awaited | Verified against the TV: a short POWER doesn't wake it from standby, a key sent right before closing the connection is dropped, and the TV sometimes ignores a press anyway. Wake-on-LAN and WAKEUP don't wake it either. The TV reports `is_on` changes over the same connection, so that is the confirmation. | Each press waits up to 4 s for the state; if it doesn't change, POWER is sent once more. When both are ignored the request fails with 503 `did not turn X`, after about 8 s at worst. |
| TV certificate stored next to `DB_PATH` | It must survive redeploys, and `/data` is already the persistent volume. Deriving the path avoids a new variable. | Moving the database moves the certificate; losing the volume means pairing again. |
| A new timer replaces the pending one of the same item | Two pending timers for one device would turn it off at the first deadline and again at the second, even if it was turned on by hand in between. | The earlier row is marked `superseded`, so a timer can't be extended without restarting its countdown. |
| Timers can't be cancelled over HTTP | Turning off is idempotent: if the device was turned off by hand early, the scheduled off changes nothing. | No way to cancel a scheduled off without touching the database. |
| A timer more than 1 hour late is dropped, not applied | After a long outage, turning something off hours late matches no one's intent. | It is marked `expired` with the delay, and the device stays on. |
| A failed timer is not retried | There is no way to know whether the previous command reached the device. | It is marked `failed` with the error and logged. |
| Schema versioned with `PRAGMA user_version` | The timers table needed a `CHECK` constraint on `status`, which SQLite can only add by rebuilding the table; a numbered script list does that once and is safe to restart. | No downgrade path: an older image on a newer database does not know the schema. |
| Request bodies over 16 KiB are refused with 413 | No endpoint takes more than a short JSON message, so a large body is only abuse. | A future endpoint with a big payload must raise `MAX_BODY_BYTES` in `main.py`. |
| `/health` answers 503 when the scheduler task is done | A dead scheduler leaves timers pending forever while the API looks fine. | The container is restarted by Docker after 3 failed checks, not by the app. |
| The Telegram bot token is redacted in logs | httpx puts the token in the request URL, and exceptions carry it into tracebacks. | The redaction is by exact value, so only secrets passed to `setup_logging` are hidden. |
| No `routers/errors.py` error schema | With the OpenAPI document disabled nothing consumed it, and every error is already `{"detail": "..."}` from the handlers in `main.py`. | The error shape is documented in the README, not generated. |
| Optional `ALLOWED_HOSTS` check, `localhost` and `127.0.0.1` always allowed | A DNS-rebinding page reaches the API under another Host. Empty keeps the check off so a fresh deploy works, and the container healthcheck keeps using localhost. | A wrong list locks out the proxy with 400 `Invalid host header`. |
| The Telegram chat is fixed by `TELEGRAM_CHAT_ID` | A `chat_id` parameter would let anyone with the key use the bot against any chat. | Messaging another chat needs a config change. |
| Allowlisted addresses skip the key on `/smart-home` | The Claude iPhone widgets refuse to hold keys, and the Shortcut alternative needs hand-made shortcuts. The widget sends a fixed non-secret `X-Client: widget` header, so a web page on that phone still needs a preflight that fails. | The address is the credential: whoever uses it controls the house, and any container inside `TRUSTED_PROXIES` can claim it, so list only the proxy's own /32. Fails closed: with the variables empty nothing is trusted. |
| One uvicorn worker | The device locks, the TV lock and the scheduler live in the process: several workers would run the same timer twice and the locks would not hold across them. | No horizontal scaling, which a home server does not need. |
| One shared API key in `X-API-Key` | The mutating endpoints take no body, so a web page open on the LAN could fire them as simple cross-origin requests. A custom header forces a preflight that fails, and the key stops direct callers too. | Shortcuts must send the header, and the key lives in the stack env. Anyone with the key controls the house. |
| No Swagger UI, ReDoc or `openapi.json` | They would serve the full contract and a request runner to anyone who reaches the container. | The contract lives in the README; `app.openapi()` still builds it for tests. |
