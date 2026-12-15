"""«Билет» промокода — подпись, переживающая рестарт сервера.

Render не хранит диск, а подписки лежат в памяти: раньше каждый деплой
стирал активированные промокоды, и пользователь терял премиум.

При активации кода сервер выдаёт подписанный билет (пользователь
хранит его в localStorage) и присылает его назад в заголовке
`X-Promo-Ticket`. Сервер проверяет подпись токеном бота — подделать
билет без токена нельзя — и восстанавливает премиум.

Срок в билете абсолютный: рестарт не продлевает и не сокращает его.
Если код отозван из `PROMOCODES` или срок вышел, билет перестаёт
действовать — пользователь возвращается на бесплатный тариф и может
купить подписку.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

TICKET_HEADER = "X-Promo-Ticket"


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def issue_ticket(
    *,
    user_id: int,
    promo: str,
    forever: bool,
    until: float | None,
    secret: str,
) -> str:
    """Собирает билет: base64(json) + HMAC-SHA256. Пустой секрет — пустой билет."""

    if not secret:
        return ""
    body = {
        "uid": int(user_id),
        "promo": promo,
        "forever": bool(forever),
        "until": float(until or 0),
        "iat": int(time.time()),
    }
    data = _b64encode(json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = hmac.new(secret.encode("utf-8"), data.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{data}.{signature}"


def verify_ticket(
    raw: str | None,
    *,
    user_id: int,
    secret: str,
    promocodes: dict[str, Any],
) -> dict[str, Any] | None:
    """Проверяет билет. Возвращает данные премиума или None.

    `None` — билета нет, подпись не сошлась, чужой пользователь, код
    отозван или срок вышел: во всех случаях премиум не восстанавливаем.
    """

    if not raw or not secret or "." not in raw:
        return None
    data, signature = raw.rsplit(".", 1)
    if not data or not signature:
        return None
    expected = hmac.new(secret.encode("utf-8"), data.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        body = json.loads(_b64decode(data))
    except (ValueError, TypeError):
        return None
    if not isinstance(body, dict) or body.get("uid") != user_id:
        return None
    promo = body.get("promo")
    if not isinstance(promo, str) or promo not in promocodes:
        return None  # код отозван
    forever = bool(body.get("forever"))
    until = float(body.get("until") or 0)
    if not forever and until <= time.time():
        return None  # срок вышел — премиум кончился, пора покупать
    return {"promo": promo, "forever": forever, "until": (until or None) if not forever else None}
