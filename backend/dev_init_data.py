#!/usr/bin/env python3
"""Генератор подписанной initData для локальных тестов API.

Нужен только разработчику: Telegram подписывает initData своим секретом,
и без реального клиента вызвать /api/analyze локально нельзя. Скрипт
подписывает данные тем же алгоритмом, что и Telegram, используя ваш
BOT_TOKEN (он и так хранится только у вас).

Пример:
    cd backend
    python dev_init_data.py                       # возьмёт BOT_TOKEN из .env
    python dev_init_data.py --token 123:AA...     # или явно
    python dev_init_data.py --curl @durov         # готовый curl-запрос

Никогда не используйте этот скрипт на проде: он создаёт «доверенную»
initData для произвольного пользователя.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


def build_init_data(bot_token: str, user: dict, auth_date: int | None = None) -> str:
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAHdev-tools",
        "user": json.dumps(user, separators=(",", ":"), ensure_ascii=False),
    }
    data_check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()
    return urlencode(fields)


def main() -> int:
    parser = argparse.ArgumentParser(description="Подписанная initData для локальных тестов Chjs")
    parser.add_argument("--token", help="BOT_TOKEN (по умолчанию берётся из окружения/.env)")
    parser.add_argument("--user-id", type=int, default=1, help="Telegram user id (по умолчанию 1)")
    parser.add_argument("--username", default="localdev", help="username пользователя")
    parser.add_argument("--api", default="http://localhost:8000", help="базовый URL бэкенда")
    parser.add_argument("--curl", metavar="TARGET", help="напечатать готовый curl для проверки TARGET")
    args = parser.parse_args()

    if load_dotenv:
        for candidate in (Path(__file__).resolve().parent / ".env", Path.cwd() / ".env"):
            if candidate.exists():
                load_dotenv(candidate, override=False)
                break

    import os

    token = (args.token or os.getenv("BOT_TOKEN") or "").strip()
    if not token:
        print("Не найден BOT_TOKEN: передайте --token или добавьте его в backend/.env", file=sys.stderr)
        return 1

    user = {"id": args.user_id, "first_name": "Local", "username": args.username, "language_code": "ru"}
    init_data = build_init_data(token, user)

    if args.curl:
        print(
            "curl -s -X POST '{api}/api/analyze' \\\n"
            "  -H 'Content-Type: application/json' \\\n"
            "  -H 'X-Telegram-Init-Data: {init}' \\\n"
            "  -d '{{\"url\": \"{target}\"}}' | python -m json.tool".format(
                api=args.api.rstrip("/"), init=init_data, target=args.curl
            )
        )
        return 0

    print(init_data)
    print("\n# Пример проверки:", file=sys.stderr)
    print(
        f"curl -s -X POST {args.api.rstrip('/')}/api/analyze "
        f"-H 'Content-Type: application/json' "
        f"-H 'X-Telegram-Init-Data: {init_data[:40]}...' "
        f"-d '{{\"url\": \"@durov\", \"init_data\": \"$(python dev_init_data.py --token ...)\"}}'",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
