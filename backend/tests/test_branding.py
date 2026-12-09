"""Проверка бренда: имя бота — это заголовок Mini App, оно должно
совпадать с названием в интерфейсе.

Раньше бот назывался «Ad Ways», а в приложении было «Chjs»: пользователь
видел в шапке Mini App одно название, а внутри — другое.
"""

import asyncio
from unittest.mock import AsyncMock, patch

from backend.bot import (
    BRAND_DESCRIPTION,
    BRAND_NAME,
    BRAND_SHORT,
    build_dispatcher,
    on_bot_startup,
)


def test_brand_name_is_product_name():
    assert BRAND_NAME.startswith("Chjs")
    assert "Ad Ways" not in BRAND_NAME
    assert "AdWays" not in BRAND_NAME


def test_brand_name_fits_telegram_limit():
    # Telegram: имя бота 1–64 символа.
    assert 1 <= len(BRAND_NAME) <= 64


def test_short_description_fits_limit():
    # Telegram: short description до 120 символов.
    assert 0 < len(BRAND_SHORT) <= 120


def test_description_fits_limit():
    # Telegram: description до 512 символов.
    assert 0 < len(BRAND_DESCRIPTION) <= 512


def test_description_mentions_free_quota():
    assert "3" in BRAND_DESCRIPTION


def test_startup_sets_bot_name_and_descriptions():
    """При старте бот обязан синхронизировать имя — иначе в шапке
    Mini App останется старое название."""

    bot = AsyncMock()
    asyncio.run(on_bot_startup(bot, "https://example.com"))

    bot.set_my_name.assert_awaited_once_with(name=BRAND_NAME)
    bot.set_my_short_description.assert_awaited_once_with(short_description=BRAND_SHORT)
    bot.set_my_description.assert_awaited_once_with(description=BRAND_DESCRIPTION)


def test_startup_registers_subscribe_command():
    bot = AsyncMock()
    asyncio.run(on_bot_startup(bot, "https://example.com"))

    commands = bot.set_my_commands.await_args.kwargs["commands"]
    names = [command.command for command in commands]
    assert "subscribe" in names
    assert "start" in names


def test_name_failure_does_not_break_startup():
    """Telegram ограничивает частоту смены имени — падение не должно
    ронять запуск бота целиком."""

    bot = AsyncMock()
    bot.set_my_name.side_effect = RuntimeError("Too Many Requests: retry later")

    asyncio.run(on_bot_startup(bot, "https://example.com"))
    # меню и команды всё равно выставлены
    bot.set_my_commands.assert_awaited_once()


def test_dispatcher_still_builds():
    dispatcher = build_dispatcher("https://example.com")
    assert dispatcher is not None
