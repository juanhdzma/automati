import asyncio
import os

from androidtvremote2 import AndroidTVRemote

from ...config import load_tv_settings
from .tv import CLIENT_NAME


async def main() -> None:
    # La llave privada del TV no debe quedar legible por otros usuarios del volumen.
    os.umask(0o077)
    tv = load_tv_settings()
    if tv.host is None:
        raise SystemExit("Falta TV_HOST")

    remote = AndroidTVRemote(CLIENT_NAME, tv.certfile, tv.keyfile, tv.host)
    await remote.async_generate_cert_if_missing()
    await remote.async_start_pairing()
    code = await asyncio.to_thread(input, "Codigo que muestra la TV: ")
    await remote.async_finish_pairing(code.strip())
    print(f"TV emparejada, cert en {tv.certfile}")


if __name__ == "__main__":
    asyncio.run(main())
