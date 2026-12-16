"""aiogram-бот: приветствие и кнопка запуска Telegram Mini App.

Бот работает только через webhook — отдельный polling-процесс на бесплатном
Render не помещается в лимиты. Диспетчер получает апдейты из FastAPI-роутера
(`router.py`) и живёт в том же event loop, что и Telethon.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ContentType, ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    BotCommandScopeDefault,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    MenuButtonDefault,
    MenuButtonWebApp,
    Message,
    PreCheckoutQuery,
    WebAppInfo,
)

try:  # и как пакет, и при запуске из backend/
    from .payments import (
        PLAN_BY_CODE,
        PLANS,
        base_price,
        build_payload,
        parse_payload,
        purchase_from_payment,
    )
except ImportError:  # pragma: no cover
    from payments import (
        PLAN_BY_CODE,
        PLANS,
        base_price,
        build_payload,
        parse_payload,
        purchase_from_payment,
    )

logger = logging.getLogger("chjs.bot")

# Платёжный провайдер звёзд: у Telegram это пустая строка.
STARS_PROVIDER = ""
PAYMENTS_READY = True

SUB_TEXT = (
    "<b>Подписка на Ad Ways</b> ⭐\n\n"
    "Бесплатно — {free} анализов в неделю. С подпиской — без ограничений:\n"
    "любой канал или чат, сколько нужно, плюс история проверок.\n\n"
    "Месяц — 300 ★. Дольше — дешевле:\n"
    "• 3 месяца — 630 ★ вместо 900 ★ (−30 %)\n"
    "• 12 месяцев — 1800 ★ вместо 3600 ★ (−50 %)\n\n"
    "Оплата проходит звёздами Telegram. Срок добавляется к текущему."
)

def sub_text(free: int) -> str:
    return SUB_TEXT.format(free=free)


START_TEXT = (
    "<b>Ad Ways — проверка Telegram-каналов и чатов</b>\n\n"
    "Отправьте боту ссылку на канал или чат — или откройте Mini App: "
    "там удобный поиск, метрики и оценка риска накрутки.\n\n"
    "Что анализируем:\n"
    "• охваты и ER канала по последним постам;\n"
    "• реакции, репосты и частоту публикаций;\n"
    "• качество аудитории чата (фото, username, удалённые аккаунты);\n"
    "• признаки накрутки по шкале 0–100.\n\n"
    "Нажмите кнопку ниже, чтобы открыть Mini App."
)

# Название бота — это и есть заголовок Mini App: Telegram показывает имя
# бота в шапке и в списке чатов, а не <title> из index.html. Держим его
# в одном месте, чтобы не расходилось с интерфейсом.
BRAND_NAME = "Ad Ways — проверка каналов"
BRAND_SHORT = "Антинакрутка для Telegram: охваты, ER и риск перед закупкой рекламы."
BRAND_DESCRIPTION = (
    "Ad Ways — проверка Telegram-каналов перед закупкой рекламы.\n\n"
    "Отправьте боту ссылку на канал или чат или откройте Mini App: "
    "охваты, ER, тематика, рекламная загрузка, качество аудитории и риск накрутки по шкале 0–100.\n\n"
    "Бесплатно — проверки в неделю, с подпиской — без ограничений."
)

# Что Telegram реально хранит как имя бота. Заполняется при старте:
# set_my_name может не сработать (лимит на частоту), тогда здесь останется
# прежнее имя — и это будет видно в /api/config, а не только в логах.
BRAND_STATE: dict[str, Any] = {
    "expected_name": BRAND_NAME,
    "actual_name": None,
    "synced": None,
    "error": None,
}

HELP_TEXT = (
    "<b>Как пользоваться</b>\n\n"
    "1. Откройте Mini App кнопкой ниже или меню слева.\n"
    "2. Вставьте ссылку: <code>@username</code>, "
    "<code>https://t.me/username</code> или <code>t.me/+invite</code>.\n"
    "3. Нажмите «Проверить» — анализ занимает несколько секунд.\n\n"
    "Приватные каналы, в которых нет аккаунта из настроек сервера, "
    "показываются в ограниченном режиме."
)


def build_dispatcher(
    webapp_url: str,
    free_limit: int = 20,
    on_purchase: Callable[[Any], tuple[bool, str]] | None = None,
) -> Dispatcher:
    """Роутер с /start, /help и покупкой подписки за звёзды.

    `on_purchase` вызывается после успешной оплаты и зачисляет срок;
    так бот не знает про хранилище подписок, а лишь сообщает о платеже.
    """

    router = Router(name="chjs")

    @router.message(CommandStart())
    async def handle_start(message: Message) -> None:
        keyboard = None
        rows: list[list[InlineKeyboardButton]] = []
        if webapp_url.startswith("https://"):
            rows.append([InlineKeyboardButton(text="🚀 Открыть Mini App", web_app=WebAppInfo(url=webapp_url))])
        if PAYMENTS_READY:
            rows.append([InlineKeyboardButton(text="⭐ Подписка за звёзды", callback_data="sub:menu")])
        if rows:
            keyboard = InlineKeyboardMarkup(inline_keyboard=rows)
        await message.answer(
            START_TEXT,
            reply_markup=keyboard,
            link_preview_is_disabled=True,
        )


    def sub_keyboard() -> InlineKeyboardMarkup:
        """Карточки тарифов: одна кнопка = один план."""

        rows = []
        for plan in PLANS:
            mark = "🔥 " if plan["popular"] else "⭐ "
            discount = f" (−{plan['discount']} %)" if plan["discount"] else ""
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"{mark}{plan['title']} — {plan['stars']} ★{discount}",
                        callback_data=f"sub:buy:{plan['code']}",
                    )
                ]
            )
        rows.append([InlineKeyboardButton(text="❌ Закрыть", callback_data="sub:close")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    @router.message(Command("subscribe"))
    async def handle_subscribe(message: Message) -> None:
        await message.answer(sub_text(free_limit), reply_markup=sub_keyboard())

    @router.callback_query(F.data == "sub:menu")
    async def handle_sub_menu(callback: CallbackQuery) -> None:
        await callback.answer()
        await callback.message.answer(sub_text(free_limit), reply_markup=sub_keyboard())

    @router.callback_query(F.data == "sub:close")
    async def handle_sub_close(callback: CallbackQuery) -> None:
        await callback.answer("Закрыто")
        try:
            await callback.message.delete()
        except Exception:  # noqa: BLE001 - сообщение могло быть уже удалено
            logger.debug("Не удалось удалить сообщение с тарифами", exc_info=True)

    @router.callback_query(F.data.startswith("sub:buy:"))
    async def handle_sub_buy(callback: CallbackQuery) -> None:
        """Выставляет счёт в звёздах. Ссылка открывается внутри Telegram."""

        plan_code = (callback.data or "").split(":", 2)[-1]
        plan = PLAN_BY_CODE.get(plan_code)
        if plan is None:
            await callback.answer("Тариф не найден", show_alert=True)
            return

        user_id = callback.from_user.id
        try:
            link = await callback.bot.create_invoice_link(
                title=f"Ad Ways Премиум — {plan['title']}",
                description=(
                    f"Анализы без ограничений на {plan['months'] * 30} дней. "
                    f"Тариф {plan['stars']} ★"
                    + (f" вместо {base_price(plan['months'])} ★." if plan["discount"] else ".")
                ),
                payload=build_payload(user_id, plan_code),
                currency="XTR",
                prices=[LabeledPrice(label=f"Ad Ways Премиум, {plan['title']}", amount=plan["stars"])],
                provider_token=STARS_PROVIDER,
            )
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось выставить счёт в звёздах")
            await callback.answer("Не получилось выставить счёт. Попробуйте позже.", show_alert=True)
            return

        await callback.answer()
        await callback.message.answer(
            f"Счёт на <b>{plan['stars']} ★</b> готов. Оплата внутри Telegram — "
            "подписка включится автоматически.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text=f"⭐ Оплатить {plan['stars']} ★", url=link)]
                ]
            ),
        )

    @router.pre_checkout_query()
    async def handle_pre_checkout(query: PreCheckoutQuery) -> None:
        """Telegram спрашивает подтверждение за 10 секунд — отвечаем сразу."""

        parsed = parse_payload(query.invoice_payload)
        if parsed is None:
            await query.answer(ok=False, error_message="Счёт устарел — выберите тариф заново.")
            return

        user_id, plan_code, _ = parsed
        plan = PLAN_BY_CODE[plan_code]
        # Счёт не должен быть оплачен с чужого аккаунта и не той суммой:
        # payload несёт user_id, сверяем его с плательщиком.
        if user_id != query.from_user.id:
            await query.answer(ok=False, error_message="Этот счёт выставлен другому аккаунту.")
            return
        if query.currency != "XTR" or query.total_amount != plan["stars"]:
            await query.answer(ok=False, error_message="Сумма счёта не совпадает с тарифом.")
            return
        await query.answer(ok=True)

    @router.message(F.content_type == ContentType.SUCCESSFUL_PAYMENT)
    async def handle_paid(message: Message) -> None:
        payment = message.successful_payment
        purchase = purchase_from_payment(payment) if payment else None
        if purchase is None:
            logger.warning("Пришёл непонятный платёж: %s", getattr(payment, "invoice_payload", "—"))
            await message.answer("Платёж получен, но не удалось его опознать. Напишите в поддержку.")
            return

        if on_purchase is not None:
            try:
                _, text = on_purchase(purchase)
            except Exception:  # noqa: BLE001
                logger.exception("Ошибка зачисления оплаты %s", purchase.charge_id)
                text = "Оплата получена. Подписка включится в течение минуты."
        else:
            text = "Оплата получена. Спасибо!"

        await message.answer(
            f"✅ <b>{text}</b>\n\nБесплатных ограничений больше нет — проверяйте сколько нужно.",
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
            "Я анализирую каналы и чаты. Откройте Mini App или отправьте /start.",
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
                BotCommand(command="subscribe", description="Подписка за звёзды"),
            ],
            scope=BotCommandScopeDefault(),
        )
    except Exception:  # noqa: BLE001
        logger.warning("Не удалось установить список команд", exc_info=True)

    # Имя бота = заголовок Mini App. Без этого в шапке остаётся старое
    # название, даже если в index.html уже новое.
    # Telegram ограничивает частоту смены имени, поэтому ошибку не
    # считаем фатальной: если не сменилось — в логах будет предупреждение.
    try:
        await bot.set_my_name(name=BRAND_NAME)
        logger.info("Имя бота синхронизировано: %s", BRAND_NAME)
        BRAND_STATE["error"] = None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось сменить имя бота: %s", exc)
        BRAND_STATE["error"] = str(exc)[:200]

    # Сверяем то, что хранит Telegram, с тем, что мы хотим показывать.
    try:
        me = await bot.get_me()
        actual = getattr(me, "first_name", None)
        BRAND_STATE["actual_name"] = actual
        BRAND_STATE["synced"] = actual == BRAND_NAME
        if not BRAND_STATE["synced"]:
            logger.warning(
                "Имя бота в Telegram: %r, ожидалось %r — Telegram мог отложить смену",
                actual,
                BRAND_NAME,
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Не удалось прочитать имя бота: %s", exc)

    try:
        await bot.set_my_short_description(short_description=BRAND_SHORT)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось обновить короткое описание: %s", exc)

    try:
        await bot.set_my_description(description=BRAND_DESCRIPTION)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось обновить описание: %s", exc)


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
                # pre_checkout_query обязателен: без него Telegram не даст
                # провести оплату звёздами. successful_payment приходит
                # внутри message, отдельного типа апдейта нет.
                allowed_updates=["message", "callback_query", "pre_checkout_query"],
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
