import os
import runpy
import sys

import pytest

from automati.logic.smart_home import pair_tv
from fakes import TV_HOST, FakePairing


@pytest.fixture
def restore_umask():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


def _run_as_script(monkeypatch):
    monkeypatch.delitem(sys.modules, "automati.logic.smart_home.pair_tv", raising=False)
    runpy.run_module("automati.logic.smart_home.pair_tv", run_name="__main__")


def test_the_script_without_tv_host_exits_before_touching_the_tv(monkeypatch):
    monkeypatch.delenv("TV_HOST", raising=False)
    monkeypatch.setattr("androidtvremote2.AndroidTVRemote", FakePairing)

    with pytest.raises(SystemExit, match="TV_HOST"):
        _run_as_script(monkeypatch)

    assert FakePairing.calls == []


def test_the_script_builds_the_certificate_paths_from_the_environment(
    monkeypatch, tmp_path, restore_umask
):
    monkeypatch.setenv("TV_HOST", TV_HOST)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "automati.db"))
    monkeypatch.setattr("androidtvremote2.AndroidTVRemote", FakePairing)
    monkeypatch.setattr("builtins.input", lambda prompt: "XYZ789")

    _run_as_script(monkeypatch)

    assert FakePairing.calls[0] == (
        "init", "automati", str(tmp_path / "tv-cert.pem"), str(tmp_path / "tv-key.pem"), TV_HOST
    )
    assert FakePairing.calls[-1] == ("finish", "XYZ789")


async def test_pairing_generates_the_cert_then_sends_the_trimmed_code(
    monkeypatch, restore_umask
):
    monkeypatch.setattr(pair_tv, "AndroidTVRemote", FakePairing)
    monkeypatch.setattr("builtins.input", lambda prompt: " ABC123 \n")

    await pair_tv.pair(TV_HOST, "/data/cert.pem", "/data/key.pem")

    assert FakePairing.calls == [
        ("init", "automati", "/data/cert.pem", "/data/key.pem", TV_HOST),
        ("cert",),
        ("start",),
        ("finish", "ABC123"),
    ]
    assert os.umask(0o022) == 0o077
