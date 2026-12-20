import ipaddress

import pytest

from automati.config import (
    REQUIRED,
    load_allowed_hosts,
    load_settings,
    load_tv_settings,
    parse_networks,
)
from automati.logic.smart_home.devices import DEVICES
from conftest import API_KEY


@pytest.mark.parametrize("name", REQUIRED)
def test_missing_variable_is_named_in_the_error(env, monkeypatch, name):
    monkeypatch.delenv(name)

    with pytest.raises(RuntimeError, match=name):
        load_settings()


def test_empty_variable_counts_as_missing(env, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")

    with pytest.raises(RuntimeError, match="TELEGRAM_BOT_TOKEN"):
        load_settings()


def test_the_api_key_needs_at_least_32_characters(env, monkeypatch):
    monkeypatch.setenv("API_KEY", "k" * 31)
    with pytest.raises(RuntimeError, match="at least 32"):
        load_settings()

    monkeypatch.setenv("API_KEY", "k" * 32)
    assert load_settings().api_key == "k" * 32


def test_each_device_gets_its_own_key(env):
    settings = load_settings()

    assert settings.tuya_keys == {
        DEVICES["fan"].dev_id: "fake-fan-key",
        DEVICES["light"].dev_id: "fake-light-key",
        DEVICES["curtain"].dev_id: "fake-curtain-key",
    }
    assert settings.api_key == API_KEY
    assert settings.telegram_bot_token == "123:test-token"
    assert settings.telegram_chat_id == "42"


def test_empty_tv_host_means_not_configured(env, monkeypatch):
    monkeypatch.setenv("TV_HOST", "")

    assert load_settings().tv.host is None


def test_tv_certificate_lives_next_to_the_database(env, monkeypatch):
    monkeypatch.setenv("DB_PATH", "/var/lib/automati/automati.db")

    tv = load_settings().tv

    assert tv.host == "192.0.2.10"
    assert tv.certfile == "/var/lib/automati/tv-cert.pem"
    assert tv.keyfile == "/var/lib/automati/tv-key.pem"


def test_db_path_defaults_to_the_data_volume(env, monkeypatch):
    monkeypatch.delenv("DB_PATH")

    assert load_settings().db_path == "/data/automati.db"


def test_tv_settings_do_not_need_the_other_variables(monkeypatch):
    for name in REQUIRED:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TV_HOST", "192.0.2.10")

    assert load_tv_settings().host == "192.0.2.10"


def test_trusted_networks_are_parsed_from_a_comma_separated_list(monkeypatch):
    monkeypatch.setenv("TRUSTED_CLIENTS", "192.168.78.10, 10.8.0.0/24,")

    assert parse_networks("TRUSTED_CLIENTS") == (
        ipaddress.ip_network("192.168.78.10/32"),
        ipaddress.ip_network("10.8.0.0/24"),
    )


def test_a_network_written_with_host_bits_is_accepted(monkeypatch):
    monkeypatch.setenv("TRUSTED_CLIENTS", "192.168.78.10/24")

    assert parse_networks("TRUSTED_CLIENTS") == (ipaddress.ip_network("192.168.78.0/24"),)


def test_trusted_networks_default_to_empty(env, monkeypatch):
    monkeypatch.delenv("TRUSTED_CLIENTS", raising=False)
    monkeypatch.delenv("TRUSTED_PROXIES", raising=False)

    settings = load_settings()

    assert (settings.trusted_clients, settings.trusted_proxies) == ((), ())


def test_an_invalid_trusted_network_is_refused(env, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXIES", "not-an-ip")

    with pytest.raises(RuntimeError, match="TRUSTED_PROXIES"):
        load_settings()


def test_allowed_hosts_are_parsed_from_a_comma_separated_list(monkeypatch):
    monkeypatch.setenv("ALLOWED_HOSTS", "automati.lan, 192.168.78.250,")

    assert load_allowed_hosts() == ("automati.lan", "192.168.78.250")


@pytest.mark.parametrize("value", [None, "", " , "])
def test_allowed_hosts_are_empty_by_default(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
    else:
        monkeypatch.setenv("ALLOWED_HOSTS", value)

    assert load_allowed_hosts() == ()
