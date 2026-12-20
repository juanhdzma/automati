# Deployment

On every push to `master`, GitHub Actions runs the tests and a `pip-audit` of the dependencies; only when both pass does it build and publish `ghcr.io/juanhdzma/automati:latest` (plus a `:<sha>` tag). The server runs it as a Portainer stack, and Watchtower pulls new images by itself.

## Stack

`docker-compose.yml` in this repo is the base. It fails on `up` if a required variable is missing, drops all capabilities, forbids privilege escalation and rotates the container logs (3 files of 10 MB). The healthcheck lives in the `Dockerfile`: `GET /health`, which answers 503 if the scheduler task has died, so Docker marks the container unhealthy. The compose file also passes `DB_PATH` (default `/data/automati.db`) and carries the label `com.centurylink.watchtower.enable=true`.

It publishes no ports and joins no network on purpose. Attach it to an internal network (a `docker-compose.override.yml` or the stack config in Portainer). The API is then at `http://automati:8000`, and every request except `/health` must send the `X-API-Key` header.

The container must be able to reach the device IPs on the LAN (TCP 6668 for Tuya, 6466 and 6467 for the TV). A regular bridge network does, since outbound traffic is routed through the host. No ports need to be opened on the host firewall.

## Environment

Upload a `stack.env` with the variables from the [Configuration](../README.md#configuration) section, including `API_KEY` (generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`). Every Shortcut must send it in the `X-API-Key` header.

`API_KEY` must have at least 32 characters; the service refuses to start with a shorter one. `DB_PATH` keeps its default, `/data/automati.db`, which is what the volume mounts.

`ALLOWED_HOSTS` is optional: a comma separated list of the `Host` values the API answers to (for example `automati`). Empty disables the check; `localhost` and `127.0.0.1` are always allowed so the healthcheck works. A request with another `Host` gets 400. Set it if the container is reachable under a name you control, so a DNS-rebinding page cannot reach it.

Request bodies over 16 KiB are refused with 413.

### Trusted proxies and clients

`TRUSTED_CLIENTS` and `TRUSTED_PROXIES` are optional and empty means nobody is trusted.

- **`TRUSTED_PROXIES`: the proxy's own address, as a /32.** Nginx Proxy Manager sets `X-Real-IP` from the TCP peer, and automati believes that header only from an address in this list. Give the proxy a fixed IP (or put it alone on a dedicated Docker network) and list `<ip>/32`. Do not list the whole Docker subnet: any other container in that range could send a forged `X-Real-IP` equal to a trusted client and call `/smart-home` without the key.
- **`TRUSTED_CLIENTS`: only addresses that belong to one device.** The `X-Client: widget` header is not a secret, so the source IP is the only barrier. Reserve a fixed LAN address for the widget phone in the router (DHCP reservation) and list its /32. Do not list VPN ranges: wg-easy masquerades every client behind one address, so listing it would trust everyone on the VPN. Over the VPN, send the key instead.

Tuya keys contain characters such as `#`, `*` and `|`. Wrap each value in single quotes so `#` isn't read as a comment. If a device answers 503 with a key error after deploying, check how the value was loaded.

## Tuya local keys

The keys come from the Smart Life account:

1. In Smart Life, open Me, Settings, Account and Security, User Code.
2. Run `fetch_keys.py <user_code>`, a personal helper script kept outside this repo, and scan the QR it opens with the Smart Life app.
3. It writes `devices-qr.json`; the `key` of each device, found by `id`, goes into its `TUYA_KEY_*` variable.

Re-pairing a device (for example after the Wi-Fi name changes; the devices are 2.4 GHz and store the SSID) changes its key, and its IP can change too. A new IP or protocol version goes into `src/automati/logic/smart_home/devices.py` and ships with a new image.

## TV pairing

Once per volume, with the container running and `TV_HOST` set:

```bash
docker exec -it automati python -m automati.logic.smart_home.pair_tv
```

The TV shows a 6-character code; type it in the console. The certificate is written to `/data/tv-cert.pem` and `/data/tv-key.pem`, readable only by the service user. Until then, `item=tv` answers 503 saying the TV isn't paired.

## Upgrades

Push to `master`. After the Actions run publishes the image, Watchtower on the server pulls it and recreates the container, because the compose service has the label `com.centurylink.watchtower.enable=true`. To force it, redeploy the stack in Portainer with "pull latest image". Pending timers are reloaded from the database at startup, and schema changes are applied then (`PRAGMA user_version`).

A newer database does not work with an older image, so rolling back across a schema change needs a restore of the backup below.

To roll back, set the image in the stack to a previous `ghcr.io/juanhdzma/automati:<sha>` tag (each Actions run publishes one) and redeploy.

## Backups

The `db` volume holds the timers database and the TV certificate. Losing it loses pending timers (the devices stay as they are) and requires pairing the TV again. The keys are not on the volume; they are in `stack.env`, and `fetch_keys.py` can recover them as long as the devices haven't been re-paired.

Compose prefixes the volume with the stack name, so it is `<stack>_db` (check with `docker volume ls`). Back it up:

```bash
docker run --rm -v <stack>_db:/data -v $PWD:/b alpine tar czf /b/automati-data.tgz /data
```

Restore into an empty volume with the container stopped:

```bash
docker run --rm -v <stack>_db:/data -v $PWD:/b alpine tar xzf /b/automati-data.tgz -C /
```

Back it up before pairing the TV again or changing the schema: the pairing certificate lives there and cannot be recreated without the TV code.
