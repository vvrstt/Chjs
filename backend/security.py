"""Безопасность Mini App: проверка initData и in-memory rate limit.

initData подписана Telegram секретом, производным от BOT_TOKEN:
    secret_key = HMAC_SHA256(key="WebAppData", msg=BOT_TOKEN)
    hash       = hex(HMAC_SHA256(secret_key, data_check_string))

Источник: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl

logger = logging.getLogger("chjs.security")

CLOCK_SKEW_SECONDS = 300


class InitDataError(Exception):
    """initData отсутствует, повреждена или подписана не нашим ботом."""

    def __init__(self, message: str, *, code: str = "invalid_init_data") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class WebAppAuth:
    user_id: int
    first_name: str
    last_name: str
    username: str | None
    language_code: str | None
    is_premium: bool
    auth_date: int

    @property
    def display_name(self) -> str:
        return " ".join(part for part in (self.first_name, self.last_name) if part).strip()


def validate_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int = 86400,
    now: float | None = None,
) -> WebAppAuth:
    """Проверяет подпись initData и возвращает данные пользователя.

    Бросает :class:`InitDataError` при любой проблеме. Никаких сетевых
    вызовов — только HMAC.
    """

    if not bot_token:
        raise InitDataError("BOT_TOKEN не настроен на сервере.", code="server_misconfigured")
    raw = (init_data or "").strip()
    if not raw:
        raise InitDataError("Не передан initData. Откройте приложение из Telegram.")
    if len(raw) > 8192:
        raise InitDataError("initData слишком большая.")

    try:
        pairs = dict(parse_qsl(raw, keep_blank_values=True, strict_parsing=False))
    except ValueError as exc:  # pragma: no cover - parse_qsl почти не падает
        raise InitDataError("initData повреждена.") from exc

    received_hash = pairs.pop("hash", "")
    if not received_hash:
        raise InitDataError("В initData отсутствует hash.")

    data_check_string = "\n".join(f"{key}={pairs[key]}" for key in sorted(pairs))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calculated = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(calculated, received_hash):
        raise InitDataError("Подпись initData неверна: запрос не от нашего Mini App.")

    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError as exc:
        raise InitDataError("Некорректный auth_date.") from exc

    current = now if now is not None else time.time()
    if auth_date <= 0:
        raise InitDataError("В initData нет auth_date.")
    if auth_date - current > CLOCK_SKEW_SECONDS:
        raise InitDataError("auth_date из будущего — проверьте часы на сервере.")
    if max_age_seconds > 0 and current - auth_date > max_age_seconds:
        raise InitDataError(
            "Сессия Mini App устарела. Закройте и откройте приложение заново.",
            code="init_data_expired",
        )

    try:
        user = json.loads(pairs.get("user", "{}"))
    except json.JSONDecodeError as exc:
        raise InitDataError("Не удалось разобрать данные пользователя.") from exc

    if not isinstance(user, dict) or not user.get("id"):
        raise InitDataError("В initData нет пользователя.")

    return WebAppAuth(
        user_id=int(user["id"]),
        first_name=str(user.get("first_name") or ""),
        last_name=str(user.get("last_name") or ""),
        username=user.get("username") or None,
        language_code=user.get("language_code") or None,
        is_premium=bool(user.get("is_premium", False)),
        auth_date=auth_date,
    )


class RateLimiter:
    """Простой лимитер в памяти процесса (без Redis на бесплатном Render)."""

    def __init__(self, per_minute: int = 20) -> None:
        self.per_minute = max(1, per_minute)
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, *, now: float | None = None) -> tuple[bool, int]:
        """Возвращает (разрешено, сколько секунд ждать)."""

        current = now if now is not None else time.monotonic()
        window = 60.0
        hits = self._hits.get(key)
        if hits is None:
            if len(self._hits) > 2000:  # защита от роста памяти
                self._hits.clear()
            hits = self._hits[key] = deque()
        while hits and current - hits[0] > window:
            hits.popleft()
        if len(hits) >= self.per_minute:
            retry_after = max(1, int(window - (current - hits[0])))
            return False, retry_after
        hits.append(current)
        return True, 0

    def info(self) -> dict[str, int]:
        return {"tracked_users": len(self._hits), "per_minute": self.per_minute}


def extract_init_data(
    *,
    body_value: str | None,
    header_value: str | None,
    authorization: str | None,
) -> str:
    """Достаёт initData из тела, X-Telegram-Init-Data или Authorization: tma."""

    if body_value:
        return body_value.strip()
    if header_value:
        return header_value.strip()
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() in ("tma", "bearer"):
            return token.strip()
    return ""


def summarize_auth(auth: WebAppAuth) -> dict[str, Any]:
    return {
        "user_id": auth.user_id,
        "username": auth.username,
        "name": auth.display_name,
    }
