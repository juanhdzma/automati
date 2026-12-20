import os
import runpy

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


def _run_as_script():
    runpy.run_module("automati.logic.smart_home.pair_tv", run_name="__main__")


def test_the_script_without_tv_host_exits_before_touching_the_tv(monkeypatch):
    monkeypatch.delenv("TV_HOST", raising=False)
    monkeypatch.setattr("androidtvremote2.AndroidTVRemote", FakePairing)
    FakePairing.calls = []

    with pytest.raises(SystemExit, match="TV_HOST"):
        _run_as_script()

    assert FakePairing.calls == []


def test_the_script_builds_the_certificate_paths_from_the_environment(
    monkeypatch, tmp_path, restore_umask
):
    monkeypatch.setenv("TV_HOST", "192.0.2.10")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "automati.db"))
    monkeypatch.setattr("androidtvremote2.AndroidTVRemote", FakePairing)
    monkeypatch.setattr("builtins.input", lambda prompt: "XYZ789")

    _run_as_script()

    assert FakePairing.calls[0] == (
        "init", "automati", str(tmp_path / "tv-cert.pem"), str(tmp_path / "tv-key.pem"), "192.0.2.10"
    )
    assert FakePairing.calls[-1] == ("finish", "XYZ789")


async def test_pairing_generates_the_cert_then_sends_the_trimmed_code(
    monkeypatch, restore_umask
):
    monkeypatch.setattr(pair_tv, "AndroidTVRemote", FakePairing)
    monkeypatch.setattr("builtins.input", lambda prompt: " ABC123 \n")

    await pair_tv.pair("192.0.2.10", "/data/cert.pem", "/data/key.pem")

    assert FakePairing.calls == [
        ("init", "automati", "/data/cert.pem", "/data/key.pem", "192.0.2.10"),
        ("cert",),
        ("start",),
        ("finish", "ABC123"),
    ]
    assert os.umask(0o022) == 0o077
