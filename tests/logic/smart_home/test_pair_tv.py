import os

import pytest

from automati.logic.smart_home import pair_tv


class FakePairing:
    calls: list[tuple] = []

    def __init__(self, client_name, certfile, keyfile, host):
        FakePairing.calls = [("init", client_name, certfile, keyfile, host)]

    async def async_generate_cert_if_missing(self):
        FakePairing.calls.append(("cert",))

    async def async_start_pairing(self):
        FakePairing.calls.append(("start",))

    async def async_finish_pairing(self, code):
        FakePairing.calls.append(("finish", code))


@pytest.fixture
def restore_umask():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


async def test_without_tv_host_it_exits_before_touching_the_tv(monkeypatch):
    monkeypatch.delenv("TV_HOST", raising=False)
    monkeypatch.setattr(pair_tv, "AndroidTVRemote", FakePairing)
    FakePairing.calls = []

    with pytest.raises(SystemExit, match="TV_HOST"):
        await pair_tv.main()

    assert FakePairing.calls == []


async def test_pairing_generates_the_cert_then_sends_the_trimmed_code(
    monkeypatch, tmp_path, restore_umask
):
    monkeypatch.setenv("TV_HOST", "192.0.2.10")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "automati.db"))
    monkeypatch.setattr(pair_tv, "AndroidTVRemote", FakePairing)
    monkeypatch.setattr("builtins.input", lambda prompt: " ABC123 \n")

    await pair_tv.main()

    assert FakePairing.calls == [
        ("init", "automati", str(tmp_path / "tv-cert.pem"), str(tmp_path / "tv-key.pem"), "192.0.2.10"),
        ("cert",),
        ("start",),
        ("finish", "ABC123"),
    ]
    assert os.umask(0o022) == 0o077
