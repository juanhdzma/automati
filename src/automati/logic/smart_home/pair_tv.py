import asyncio
import os

from androidtvremote2 import AndroidTVRemote

from .tv import CLIENT_NAME


async def pair(host: str, certfile: str, keyfile: str) -> None:
    # The TV private key must not be readable by other users of the volume.
    os.umask(0o077)
    remote = AndroidTVRemote(CLIENT_NAME, certfile, keyfile, host)
    await remote.async_generate_cert_if_missing()
    await remote.async_start_pairing()
    code = await asyncio.to_thread(input, "Code shown by the TV: ")
    await remote.async_finish_pairing(code.strip())
    print(f"TV paired, certificate at {certfile}")


if __name__ == "__main__":
    from ...config import load_tv_settings

    tv = load_tv_settings()
    if tv.host is None:
        raise SystemExit("TV_HOST is missing")
    asyncio.run(pair(tv.host, tv.certfile, tv.keyfile))
