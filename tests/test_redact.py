"""Tests for milk_man.discover.redact: which keys count as secrets."""

import pytest

from milk_man.discover.redact import REDACTED, is_sensitive_key, redact


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "Password",
        "new_password",
        "passwd",
        "token",
        "accessToken",
        "refresh_token",
        "api_key",
        "apiKey",
        "X-API-Key",
        "apikey",
        "client_secret",
        "Authorization",
        "auth",
        "sessionid",
        "session_id",
        "csrfmiddlewaretoken",
        "APIToken",
        "DBPassword",
        "SSOToken",
        "private_key",
    ],
)
def test_sensitive_keys(key):
    assert is_sensitive_key(key)


@pytest.mark.parametrize(
    "key",
    ["author", "authors", "primary_key", "key", "keyword", "passenger", "tokenizer", "name", 3],
)
def test_ordinary_keys_are_kept(key):
    assert not is_sensitive_key(key)


def test_redact_walks_nested_dicts_and_lists():
    value = {
        "users": [{"name": "ada", "password": "x"}, {"name": "bob", "token": "y"}],
        "meta": {"auth": {"anything": "z"}},
    }

    assert redact(value) == {
        "users": [{"name": "ada", "password": REDACTED}, {"name": "bob", "token": REDACTED}],
        "meta": {"auth": REDACTED},
    }


def test_redact_leaves_input_unchanged():
    value = {"password": "x"}

    redact(value)

    assert value == {"password": "x"}
