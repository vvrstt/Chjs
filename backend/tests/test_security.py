"""Тесты проверки initData и rate limiter — без сети и без Telegram."""

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest

from backend.security import (
    InitDataError,
    RateLimiter,
    extract_init_data,
    validate_init_data,
)

BOT_TOKEN = "123456789:AAHtest-token-for-unit-tests-only"


def make_init_data(token: str, user: dict, auth_date: int | None = None, **extra: str) -> str:
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAFtest",
        "user": json.dumps(user, separators=(",", ":")),
        **extra,
    }
    data_check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


USER = {
    "id": 777,
    "first_name": "Иван",
    "last_name": "Петров",
    "username": "ivan",
    "language_code": "ru",
}


def test_valid_init_data_is_accepted():
    auth = validate_init_data(make_init_data(BOT_TOKEN, USER), BOT_TOKEN)
    assert auth.user_id == 777
    assert auth.username == "ivan"
    assert auth.display_name == "Иван Петров"


def test_tampered_user_is_rejected():
    raw = make_init_data(BOT_TOKEN, USER)
    tampered = raw.replace("ivan", "hacker")
    with pytest.raises(InitDataError):
        validate_init_data(tampered, BOT_TOKEN)


def test_other_bot_token_is_rejected():
    raw = make_init_data("999999:another-token-value", USER)
    with pytest.raises(InitDataError):
        validate_init_data(raw, BOT_TOKEN)


def test_stale_auth_date_is_rejected():
    raw = make_init_data(BOT_TOKEN, USER, auth_date=int(time.time()) - 90000)
    with pytest.raises(InitDataError):
        validate_init_data(raw, BOT_TOKEN, max_age_seconds=86400)


def test_missing_hash_is_rejected():
    with pytest.raises(InitDataError):
        validate_init_data("auth_date=1&user=%7B%7D", BOT_TOKEN)


def test_empty_init_data_is_rejected():
    with pytest.raises(InitDataError):
        validate_init_data("", BOT_TOKEN)


def test_extract_init_data_sources():
    assert extract_init_data(body_value="a=1", header_value="b=2", authorization=None) == "a=1"
    assert extract_init_data(body_value=None, header_value="b=2", authorization=None) == "b=2"
    assert extract_init_data(body_value=None, header_value=None, authorization="tma c=3") == "c=3"
    assert extract_init_data(body_value="", header_value="", authorization="Bearer d=4") == "d=4"
    assert extract_init_data(body_value=None, header_value=None, authorization=None) == ""


def test_rate_limiter():
    limiter = RateLimiter(per_minute=3)
    assert limiter.check("u1", now=100.0) == (True, 0)
    assert limiter.check("u1", now=101.0) == (True, 0)
    assert limiter.check("u1", now=102.0) == (True, 0)
    allowed, retry_after = limiter.check("u1", now=103.0)
    assert allowed is False and retry_after > 0
    # Окно сдвинулось — снова можно.
    assert limiter.check("u1", now=161.0)[0] is True
    # Другой пользователь не ограничен.
    assert limiter.check("u2", now=103.0)[0] is True
