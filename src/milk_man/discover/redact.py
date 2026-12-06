"""Mask secret values in captured traffic before it is stored.

A key is sensitive when one of its words names a secret. Keys are split into
words on punctuation and camelCase, so "accessToken", "api_key" and
"X-Session-Id" are masked while "author", "primary_key" and "tokenizer" are not.
"""

import re
from typing import Any

REDACTED = "[REDACTED]"

# Any one of these words marks a key as sensitive.
SENSITIVE_WORDS = {
    "auth",
    "authorization",
    "cookie",
    "cookies",
    "credential",
    "credentials",
    "csrf",
    "csrftoken",
    "jwt",
    "otp",
    "pass",
    "passcode",
    "passphrase",
    "passwd",
    "password",
    "passwords",
    "pwd",
    "secret",
    "secrets",
    "session",
    "sessionid",
    "token",
    "tokens",
}

# Two adjacent words that together mark a key as sensitive ("api_key").
SENSITIVE_PAIRS = {
    ("access", "key"),
    ("api", "key"),
    ("private", "key"),
    ("secret", "key"),
}

# Single words that are those pairs run together ("apikey").
SENSITIVE_JOINED = {"".join(pair) for pair in SENSITIVE_PAIRS}

# A word ending in one of these is sensitive too. This catches run-together
# names ("csrfmiddlewaretoken") and acronym prefixes that camelCase splitting
# keeps in one word ("APIToken" -> "apitoken", "DBPassword" -> "dbpassword").
SENSITIVE_SUFFIXES = ("token", "password", "passwd", "secret")


def _key_words(key: str) -> list[str]:
    """Split a key into lowercase words on punctuation and camelCase boundaries."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key)
    return [word for word in re.split(r"[^a-zA-Z0-9]+", spaced.lower()) if word]


def is_sensitive_key(key: object) -> bool:
    """Return True if a key's name suggests its value is a secret."""
    if not isinstance(key, str):
        return False
    words = _key_words(key)
    if any(
        word in SENSITIVE_WORDS
        or word in SENSITIVE_JOINED
        or word.endswith(SENSITIVE_SUFFIXES)
        for word in words
    ):
        return True
    return any(pair in SENSITIVE_PAIRS for pair in zip(words, words[1:], strict=False))


def redact(value: Any) -> Any:
    """Return a copy of value with the values of sensitive keys masked, at any depth."""
    if isinstance(value, dict):
        return {
            key: REDACTED if is_sensitive_key(key) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value
