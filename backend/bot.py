"""aiogram-бот: приветствие и кнопка запуска Telegram Mini App.

Бот работает только через webhook — отдельный polling-процесс на бесплатном
Render не помещается в лимиты. Диспетчер получает апдейты из FastAPI-роутера
(`router.py`) и живёт в том же event loop, что и Telethon.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    BotCommandScopeDefault,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonDefault,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)

logger = logging.getLogger("chjs.bot")

START_TEXT = (
    "<b>Chjs — проверка Telegram-каналов, чатов и ботов</b>\n\n"
    "Отправьте боту ссылку на канал, чат или бота — или откройте Mini App: "
    "там удобный поиск, метрики и оценка риска накрутки.\n\n"
    "Что анализируем:\n"
    "• охваты и ER канала по последним постам;\n"
    "• реакции, репосты и частоту публикаций;\n"
    "• качество аудитории чата (фото, username, удалённые аккаунты);\n"
    "• признаки накрутки по шкале 0–100.\n\n"
    "Нажмите кнопку ниже, чтобы открыть Mini App."
)

HELP_TEXT = (
    "<b>Как пользоваться</b>\n\n"
    "1. Откройте Mini App кнопкой ниже или меню слева.\n"
    "2. Вставьте ссылку: <code>@username</code>, "
    "<code>https://t.me/username</code> или <code>t.me/+invite</code>.\n"
    "3. Нажмите «Проверить» — анализ занимает несколько секунд.\n\n"
    "Приватные каналы, в которых нет аккаунта из настроек сервера, "
    "показываются в ограниченном режиме."
)


def build_dispatcher(webapp_url: str) -> Dispatcher:
    """Роутер с /start и /help. webapp_url может быть пустым — тогда без кнопки."""

    router = Router(name="chjs")

    @router.message(CommandStart())
    async def handle_start(message: Message) -> None:
        keyboard = None
        if webapp_url.startswith("https://"):
            keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="🚀 Открыть Mini App", web_app=WebAppInfo(url=webapp_url))]
                ]
            )
        await message.answer(
            START_TEXT,
            reply_markup=keyboard,
            link_preview_is_disabled=True,
        )

    @router.message(Command("help"))
    async def handle_help(message: Message) -> None:
        await message.answer(HELP_TEXT, link_preview_is_disabled=True)

    @router.message()
    async def handle_any(message: Message) -> None:
        text = (message.text or "").strip()
        if text.startswith("@") or "t.me/" in text or text.startswith("tg://"):
            await message.answer(
                "Похоже на ссылку. Статистику и риск накрутки удобнее смотреть в Mini App — "
                "нажмите кнопку ниже.",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            InlineKeyboardButton(
                                text="📊 Проверить в Mini App",
                                web_app=WebAppInfo(url=webapp_url or "https://t.me"),
                            )
                        ]
                    ]
                )
                if webapp_url.startswith("https://")
                else None,
                link_preview_is_disabled=True,
            )
            return
        await message.answer(
            "Я анализирую каналы, чаты и ботов. Откройте Mini App или отправьте /start.",
            link_preview_is_disabled=True,
        )

    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    return dispatcher


def create_bot(token: str) -> Bot:
    return Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )


async def on_bot_startup(bot: Bot, webapp_url: str) -> None:
    """Меню-кнопка и команды бота. Все вызовы — best effort."""

    if webapp_url.startswith("https://"):
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="📊 Проверить", web_app=WebAppInfo(url=webapp_url))
            )
            logger.info("Меню-кнопка Mini App установлена: %s", webapp_url)
        except Exception:  # noqa: BLE001
            logger.warning("Не удалось установить меню-кнопку Mini App", exc_info=True)
    else:
        try:
            await bot.set_chat_menu_button(menu_button=MenuButtonDefault())
        except Exception:  # noqa: BLE001
            logger.debug("Не удалось сбросить меню-кнопку", exc_info=True)

    try:
        await bot.set_my_commands(
            commands=[
                BotCommand(command="start", description="Открыть Mini App"),
                BotCommand(command="help", description="Как пользоваться"),
            ],
            scope=BotCommandScopeDefault(),
        )
    except Exception:  # noqa: BLE001
        logger.warning("Не удалось установить список команд", exc_info=True)


async def register_webhook(
    bot: Bot,
    *,
    webhook_url: str,
    secret_token: str,
    attempts: int = 5,
    delay: float = 12.0,
) -> bool:
    """Устанавливает вебхук в Telegram с повторами.

    Render может стартовать контейнер раньше, чем поднимется сеть, поэтому
    первая попытка setWebhook иногда падает. Это не повод ронять сервис.
    """

    for attempt in range(1, attempts + 1):
        try:
            await bot.set_webhook(
                url=webhook_url,
                secret_token=secret_token or None,
                allowed_updates=["message", "callback_query"],
                drop_pending_updates=True,
                max_connections=20,
            )
            logger.info("Вебхук установлен: %s", webhook_url)
            return True
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Вебхук не установлен (попытка %s/%s): %s", attempt, attempts, exc
            )
            if attempt < attempts:
                await asyncio.sleep(delay)
    logger.error("Не удалось установить вебхук %s после %s попыток", webhook_url, attempts)
    return False
