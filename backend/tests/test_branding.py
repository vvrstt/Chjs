"""Проверка бренда: имя бота — это заголовок Mini App, оно должно
совпадать с названием в интерфейсе.

Раньше бот назывался «Ad Ways», а в приложении было «Chjs»: пользователь
видел в шапке Mini App одно название, а внутри — другое.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from backend.bot import (
    BRAND_DESCRIPTION,
    BRAND_NAME,
    BRAND_SHORT,
    BRAND_STATE,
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



# --- фактическое имя из Telegram --------------------------------------
#
# set_my_name может не сработать: у Telegram лимит на частоту смены имени.
# Тогда в шапке останется старое название, а мы об этом узнаем только из
# логов — что владельцу бота недоступно. Поэтому фактическое имя пишется
# в BRAND_STATE и уходит в /api/config.


def _reset_brand_state():
    BRAND_STATE.update(
        {"expected_name": BRAND_NAME, "actual_name": None, "synced": None, "error": None}
    )


def _bot_returning(first_name=None, *, rename_error=None, me_error=None):
    bot = AsyncMock()
    if rename_error is not None:
        bot.set_my_name.side_effect = rename_error
    if me_error is not None:
        bot.get_me.side_effect = me_error
    else:
        bot.get_me.return_value = SimpleNamespace(first_name=first_name)
    return bot


def test_startup_records_actual_name_when_synced():
    """Telegram принял имя — состояние говорит, что всё совпало."""

    _reset_brand_state()
    asyncio.run(on_bot_startup(_bot_returning(BRAND_NAME), "https://example.com"))

    assert BRAND_STATE["expected_name"] == BRAND_NAME
    assert BRAND_STATE["actual_name"] == BRAND_NAME
    assert BRAND_STATE["synced"] is True
    assert BRAND_STATE["error"] is None


def test_startup_records_mismatch_when_telegram_kept_old_name():
    """Telegram отложил смену — расхождение видно, ошибки при этом нет."""

    _reset_brand_state()
    asyncio.run(on_bot_startup(_bot_returning("Ad Ways"), "https://example.com"))

    assert BRAND_STATE["actual_name"] == "Ad Ways"
    assert BRAND_STATE["synced"] is False
    assert BRAND_STATE["error"] is None


def test_startup_stores_error_when_rename_failed():
    """Отказ по частоте сохраняем текстом, а не только в лог."""

    _reset_brand_state()
    bot = _bot_returning("Ad Ways", rename_error=RuntimeError("Too Many Requests: retry after 60"))
    asyncio.run(on_bot_startup(bot, "https://example.com"))

    assert "Too Many Requests" in BRAND_STATE["error"]
    assert BRAND_STATE["synced"] is False


def test_startup_survives_get_me_failure():
    """Не смогли прочитать имя — старт всё равно прошёл, synced неизвестен."""

    _reset_brand_state()
    bot = _bot_returning(me_error=RuntimeError("network down"))
    asyncio.run(on_bot_startup(bot, "https://example.com"))

    assert BRAND_STATE["actual_name"] is None
    assert BRAND_STATE["synced"] is None
    bot.set_my_commands.assert_awaited_once()


def test_config_endpoint_uses_shared_brand_state():
    """/api/config отдаёт именно то состояние, которое пишет startup."""

    import backend.bot as bot_module
    import backend.main as main_module

    assert main_module.BRAND_STATE is bot_module.BRAND_STATE
