#!/usr/bin/env python3
"""Одна локальная генерация StringSession для Telethon.

Запускать на СВОЁМ компьютере (не на Render!):
    cd backend
    python generate_session.py

Скрипт попросит номер телефона, код из Telegram и (если включён) пароль
двухфакторной аутентификации, после чего напечатает строку:

    TELETHON_SESSION=1BVtsOK...

Её нужно вставить в переменную окружения TELETHON_SESSION на Render
(Environment → Add Environment Variable). Никаких файлов .session
на диске не создаётся — только строка в переменной.
"""

from __future__ import annotations

import asyncio
import getpass
import os
import sys

try:
    from dotenv import load_dotenv
    from telethon import TelegramClient
    from telethon.errors import SessionPasswordNeededError
    from telethon.sessions import StringSession
except ImportError as exc:  # pragma: no cover - подсказка при отсутствии зависимостей
    print(f"Не хватает зависимости: {exc.name}. Установите: pip install -r requirements.txt")
    raise SystemExit(1) from exc


def _prompt(label: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip()
    return value or (default or "")


async def main() -> int:
    load_dotenv()

    api_id_raw = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()

    if not api_id_raw or not api_hash:
        print("Нужны API_ID и API_HASH с https://my.telegram.org → API development tools.")
        api_id_raw = _prompt("API_ID")
        api_hash = _prompt("API_HASH")

    try:
        api_id = int(api_id_raw)
    except ValueError:
        print("API_ID должен быть числом.")
        return 1

    phone = _prompt("Номер телефона в международном формате (+79991234567)")

    try:
        client = TelegramClient(
            StringSession(),
            api_id,
            api_hash,
            device_model="Chjs Session Generator",
            system_version="1.0",
            app_version="1.0",
        )
        await client.connect()

        if not await client.is_user_authorized():
            sent = await client.send_code_request(phone)
            code = _prompt("Код из Telegram/SMS")
            try:
                await client.sign_in(phone=phone, code=code, phone_code_hash=sent.phone_code_hash)
            except SessionPasswordNeededError:
                password = getpass.getpass("Пароль двухфакторной аутентификации: ")
                await client.sign_in(password=password)

        me = await client.get_me()
        session_string = StringSession.save(client.session)

        print("\n" + "=" * 72)
        print(f"Успешно вошли как: {me.first_name or ''} @{me.username or '—'} (id={me.id})")
        print("Строка TELETHON_SESSION (ниже, целиком одной строкой):\n")
        print(session_string)
        print("\n" + "=" * 72)
        print(
            "Скопируйте её в Render: Environment → Add Environment Variable → "
            "TELETHON_SESSION.\nСтрока == полный доступ к аккаунту: не публикуйте её "
            "в git, чатах и скриншотах.\n"
        )

        await client.disconnect()
        return 0

    except KeyboardInterrupt:
        print("\nОтменено.")
        return 130
    except Exception as exc:  # noqa: BLE001 - человекочитаемый вывод для CLI
        print(f"\nОшибка: {exc.__class__.__name__}: {exc}")
        print("Проверьте номер, код, пароль 2FA и доступ к api.telegram.org.")
        return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
