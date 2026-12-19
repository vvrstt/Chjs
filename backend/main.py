"""FastAPI: /health, /api/analyze, /webhook и раздача статики Mini App.

Один процесс, один asyncio event loop: FastAPI (uvicorn) + aiogram (webhook) +
Telethon (живёт на своём фоновом loop-поте). Это укладывается в ограничения
бесплатного Render (1 CPU / 512 MB, без фоновых воркеров).
"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .analyzer import AnalyzerError, InvalidTargetError, TelegramAnalyzer, normalize_target
except ImportError:  # pragma: no cover
    from analyzer import AnalyzerError, InvalidTargetError, TelegramAnalyzer, normalize_target
try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .bot import BRAND_STATE, build_dispatcher, create_bot, on_bot_startup, register_webhook
except ImportError:  # pragma: no cover
    from bot import BRAND_STATE, build_dispatcher, create_bot, on_bot_startup, register_webhook
try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .config import FRONTEND_DIR, Settings, configure_logging
except ImportError:  # pragma: no cover
    from config import FRONTEND_DIR, Settings, configure_logging
try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .payments import PLAN_BY_CODE, base_price, build_payload, plans_for_ui
except ImportError:  # pragma: no cover
    from payments import PLAN_BY_CODE, base_price, build_payload, plans_for_ui
try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .subscriptions import PROMOCODES, SubscriptionStore
except ImportError:  # pragma: no cover
    from subscriptions import PROMOCODES, SubscriptionStore
try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .tickets import TICKET_HEADER, issue_ticket, verify_ticket
except ImportError:  # pragma: no cover
    from tickets import TICKET_HEADER, issue_ticket, verify_ticket
try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .reports import build_report_data, decode_report, encode_report, sign_report, verify_report
except ImportError:  # pragma: no cover
    from reports import build_report_data, decode_report, encode_report, sign_report, verify_report
try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .tracker import Tracker
except ImportError:  # pragma: no cover
    from tracker import Tracker
try:  # запуск и как пакет (uvicorn backend.main:app), и из backend/
    from .security import (
        InitDataError,
        RateLimiter,
        WebAppAuth,
        extract_init_data,
        summarize_auth,
        validate_init_data,
    )
except ImportError:  # pragma: no cover
    from security import (
        InitDataError,
        RateLimiter,
        WebAppAuth,
        extract_init_data,
        summarize_auth,
        validate_init_data,
    )

logger = logging.getLogger("chjs.api")

STARTED_AT = time.time()


class AnalyzeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=512, description="@username, t.me/... или t.me/+invite")
    init_data: str | None = Field(default=None, description="Telegram.WebApp.initData")
    initData: str | None = Field(default=None, description="Алиас init_data для JS-клиентов")


# Пауза между каналами в пакетной проверке: Telegram отвечает flood_wait
# за частые запросы, а бесплатный Render имеет 1 CPU.
BATCH_PAUSE_SECONDS = 1.2


class BatchRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=25)
    init_data: str | None = None
    initData: str | None = None


class CheckoutRequest(BaseModel):
    plan: str = Field(min_length=1, max_length=8)
    init_data: str | None = None
    initData: str | None = None


class PromoRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    init_data: str | None = None
    initData: str | None = None


class OverlapRequest(BaseModel):
    a: str = Field(min_length=1, max_length=512)
    b: str = Field(min_length=1, max_length=512)
    init_data: str | None = None
    initData: str | None = None


class WatchRequest(BaseModel):
    url: str = Field(min_length=1, max_length=512)
    init_data: str | None = None
    initData: str | None = None


def _batch_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Сжимает полный ответ анализа до строки таблицы.

    25 полных отчётов — это мегабайты JSON и мобильный интернет пользователя.
    Для пакетной проверки нужны только цифры для решения и ссылка на канал.
    """

    entity = result.get("entity") or {}
    stats = result.get("stats") or {}
    period = result.get("period") or {}
    theme = result.get("theme") or {}
    ad = result.get("ad") or {}
    risk = result.get("risk") or {}
    price = ad.get("price") or {}
    load = ad.get("ad_load") or {}
    ctr = ad.get("ctr") or {}
    trend = period.get("trend") or {}
    cpm = (theme.get("cpm") or {})

    return {
        "input": result.get("input"),
        "title": entity.get("title"),
        "username": entity.get("username"),
        "type": entity.get("type"),
        "subscribers": entity.get("subscribers") or entity.get("participants"),
        "median_views": period.get("mature_median_views") or stats.get("median_views"),
        "er_percent": stats.get("er_percent"),
        "theme": theme.get("label"),
        "theme_code": theme.get("code"),
        "cpm": {"low": cpm.get("low"), "mid": cpm.get("mid"), "high": cpm.get("high")},
        "price": {"low": price.get("low"), "mid": price.get("mid"), "high": price.get("high")},
        "ad_share_percent": load.get("share_percent"),
        "ad_drop_percent": load.get("drop_percent"),
        "reach_for_ads": ad.get("reach_estimate"),
        "ctr_percent": ctr.get("percent"),
        "cpc": ctr.get("cpc"),
        "risk_score": risk.get("score"),
        "risk_label": risk.get("label"),
        "trend_percent": trend.get("change_percent"),
        "analyzed_at": result.get("analyzed_at"),
    }


def _error(status: int, code: str, message: str, **extra: Any) -> JSONResponse:
    payload: dict[str, Any] = {"ok": False, "error": {"code": code, "message": message}}
    payload["error"].update(extra)
    return JSONResponse(payload, status_code=status)


def _client_ip(request: Request) -> str:
    forwarded = (request.headers.get("X-Forwarded-For") or "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client and request.client.host else "unknown"


def _jaccard(a: set[str], b: set[str]) -> tuple[int, float]:
    """Общие username и процент пересечения (Jaccard) двух выборок."""
    shared = len(a & b)
    union = len(a | b)
    return shared, (round(shared / union * 100, 1) if union else 0.0)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.load()
    configure_logging(settings.log_level)
    settings.log_problems()

    analyzers: list[TelegramAnalyzer] = []
    rr_index = 0
    tracker: Tracker | None = None
    bot = None
    dispatcher = None
    webhook_task: asyncio.Task[bool] | None = None
    recovery_task: asyncio.Task[None] | None = None
    limiter = RateLimiter(settings.rate_limit_per_minute)
    guest_limiter = RateLimiter(settings.browser_rate_limit_per_minute)
    subscriptions = SubscriptionStore(free_limit=settings.free_analyses_per_week)

    async def notify_tracking(user_id: int, text: str) -> None:
        if bot is None:
            return
        try:
            await bot.send_message(user_id, text)
        except Exception:  # noqa: BLE001
            logger.warning("Не удалось отправить уведомление слежки %s", user_id, exc_info=True)

    def ensure_tracker() -> Tracker | None:
        nonlocal tracker
        if tracker is None and analyzers:
            tracker = Tracker(analyzers[0].client)
            if bot is not None:
                tracker.attach_notify(notify_tracking)
            tracker.start()
        return tracker

    def apply_stars_purchase(purchase: Any) -> tuple[bool, str]:
        """Зачисляет оплаченный звёздами срок. Вызывается из бота.

        Журнал (если настроен) обновляется внутри store, а дедупликация
        по charge_id защищает от повторной доставки одного платежа.
        """

        applied, message, _ = subscriptions.apply_purchase(
            purchase.user_id,
            purchase.months,
            charge_id=purchase.charge_id,
            plan_code=purchase.plan_code,
            stars=purchase.stars,
        )
        return applied, message

    async def restore_star_purchases() -> None:
        """Поднимает оплаты из реестра звёзд после рестарта контейнера.

        Render не хранит диск, а платежи живут в Telegram вечно: читаем
        историю транзакций бота и зачисляем всё, чего ещё нет в памяти.
        Ошибки глотаем — это восстановление, а не критический путь.
        """

        if bot is None:
            return
        try:
            from aiogram.types import GetStarTransactions  # локально: не тянем на старте
        except Exception:  # noqa: BLE001
            return

        try:
            from .payments import purchase_from_transaction
        except ImportError:  # pragma: no cover
            from payments import purchase_from_transaction

        restored = 0
        offset = 0
        try:
            while True:
                batch = await bot(GetStarTransactions(offset=offset, limit=100))
                transactions = list(getattr(batch, "transactions", []) or [])
                if not transactions:
                    break
                for transaction in transactions:
                    purchase = purchase_from_transaction(transaction)
                    if purchase is None:
                        continue
                    applied, _ = apply_stars_purchase(purchase)
                    if applied:
                        restored += 1
                offset += len(transactions)
                if len(transactions) < 100 or offset >= 1000:
                    break
        except Exception:  # noqa: BLE001
            logger.warning("Не удалось прочитать реестр звёздных платежей", exc_info=True)
            return

        if restored:
            logger.info("Восстановлено оплат из реестра звёзд: %s", restored)
    health_state: dict[str, Any] = {"telegram": "not_configured", "bot": "not_configured"}

    async def ensure_analyzers(reraise: bool) -> list[TelegramAnalyzer]:
        """Идемпотентный запуск пула Telethon-клиентов (по сессии на аккаунт)."""

        if analyzers:
            return analyzers
        if not settings.analyzer_ready:
            return analyzers
        last_error: Exception | None = None
        for idx, sess in enumerate(settings.telethon_sessions, 1):
            candidate: TelegramAnalyzer | None = None
            try:
                candidate = TelegramAnalyzer(
                    api_id=settings.api_id,
                    api_hash=settings.api_hash,
                    session_string=sess,
                    posts_limit=settings.posts_limit,
                    window_days=settings.window_days,
                    participants_limit=settings.participants_limit,
                    cache_ttl=settings.cache_ttl,
                    cache_size=settings.cache_size,
                    request_timeout=settings.request_timeout,
                    concurrency=settings.analysis_concurrency,
                )
                await candidate.start()
            except AnalyzerError as exc:
                last_error = exc
                logger.error("Telethon-аккаунт не запущен: %s", exc.message)
            except Exception as exc:  # noqa: BLE001
                if candidate is None:
                    # Ошибка разбора/валидации сессии — не сервер недоступен, не рейзим.
                    logger.warning("Сессия #%s повреждена или невалидна: %s", idx, exc)
                else:
                    last_error = exc
                    logger.exception("Неожиданная ошибка запуска Telethon-аккаунта")
            else:
                analyzers.append(candidate)
                continue
            if candidate is not None:
                try:
                    await candidate.stop()
                except Exception:  # noqa: BLE001
                    logger.warning("Не удалось остановить сессию #%s", idx)
        if not analyzers:
            health_state["telegram"] = "error"
            if reraise and last_error is not None:
                raise last_error
            return analyzers
        health_state["telegram"] = "ok"
        ensure_tracker()
        return analyzers

    def pick_analyzer() -> TelegramAnalyzer | None:
        """Round-robin по аккаунтам с пропуском тех, что в кулдауне после FloodWait."""
        nonlocal rr_index
        if not analyzers:
            return None
        for _ in range(len(analyzers)):
            a = analyzers[rr_index % len(analyzers)]
            rr_index += 1
            if not a.in_cooldown():
                return a
        return analyzers[0]  # все в кулдауне — вернём первый (сам отдаст 429)

    async def recover_telegram() -> None:
        """Повторные попытки поднять клиент, если старт пришёлся на сбой сети."""

        for attempt in range(1, 11):
            await asyncio.sleep(min(60, 10 * attempt))
            if await ensure_analyzers(reraise=False):
                logger.info("Telethon поднят повторной попыткой (%s)", attempt)
                return
        logger.error("Telethon так и не поднялся — проверьте TELETHON_SESSIONS и доступ к api.telegram.org")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal bot, dispatcher, webhook_task, recovery_task

        if settings.analyzer_ready:
            await ensure_analyzers(reraise=False)
            if not analyzers and health_state["telegram"] != "ok":
                recovery_task = asyncio.create_task(recover_telegram(), name="chjs-telegram-recovery")
        else:
            logger.warning("Telethon пропущен: не заданы API_ID/API_HASH/TELETHON_SESSIONS")

        if settings.bot_ready:
            try:
                bot = create_bot(settings.bot_token)
                dispatcher = build_dispatcher(
                    settings.webapp_url,
                    free_limit=settings.free_analyses_per_week,
                    on_purchase=apply_stars_purchase,
                )
                await dispatcher.emit_startup(bot=bot, dispatcher=dispatcher)
                await on_bot_startup(bot, settings.webapp_url)
                if settings.webhook_url:
                    # В фоне: сеть на Render может подняться позже приложения.
                    webhook_task = asyncio.create_task(
                        register_webhook(
                            bot,
                            webhook_url=settings.webhook_url,
                            secret_token=settings.webhook_secret,
                        ),
                        name="chjs-set-webhook",
                    )
                health_state["bot"] = "ok"
                if tracker is not None:
                    tracker.attach_notify(notify_tracking)
                # В фоне: реестр звёзд не должен задерживать готовность сервиса.
                asyncio.create_task(restore_star_purchases(), name="chjs-restore-stars")
            except Exception:  # noqa: BLE001
                health_state["bot"] = "error"
                logger.exception("Не удалось инициализировать бота")
        else:
            logger.warning("Бот пропущен: BOT_TOKEN пуст или некорректен")

        app.state.analyzers = analyzers
        app.state.bot = bot
        app.state.dispatcher = dispatcher
        app.state.settings = settings
        app.state.limiter = limiter
        logger.info("Приложение готово к работе")

        try:
            yield
        finally:
            logger.info("Останавливаем сервисы…")
            if recovery_task is not None and not recovery_task.done():
                recovery_task.cancel()
                try:
                    await recovery_task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
            if webhook_task is not None and not webhook_task.done():
                webhook_task.cancel()
                try:
                    await webhook_task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
            if dispatcher is not None and bot is not None:
                try:
                    await dispatcher.emit_shutdown(bot=bot, dispatcher=dispatcher)
                except Exception:  # noqa: BLE001
                    logger.debug("Ошибка остановки dispatcher", exc_info=True)
            if bot is not None:
                try:
                    await bot.session.close()
                except Exception:  # noqa: BLE001
                    logger.debug("Ошибка закрытия сессии бота", exc_info=True)
            if tracker is not None:
                await tracker.stop()
            for a in analyzers:
                await a.stop()

    app = FastAPI(
        title="Ad Ways — аналитика Telegram-каналов",
        description="Аналитика Telegram-каналов и чатов: охваты, ER и качество аудитории.",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Telegram-Init-Data", "Authorization", TICKET_HEADER],
        max_age=86400,
    )

    # -- служебные эндпоинты ----------------------------------------------

    @app.get("/health")
    async def health() -> dict[str, Any]:
        uptime = int(time.time() - STARTED_AT)
        return {
            "status": "ok",
            "uptime_seconds": uptime,
            "telegram": health_state["telegram"],
            "bot": health_state["bot"],
            "cache": {
                "analyzers": len(analyzers),
                "active": sum(1 for a in analyzers if not a.in_cooldown()),
                "cache": analyzers[0].cache_info() if analyzers else None,
            },
        }

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "service": "chjs",
            "status": "ok",
            "docs": "/docs",
            "api": {"analyze": "POST /api/analyze", "health": "GET /health"},
        }

    @app.get("/api/config")
    async def api_config() -> dict[str, Any]:
        return {
            "ok": True,
            "limits": {
                "posts": settings.posts_limit,
                "window_days": settings.window_days,
                "participants": settings.participants_limit,
            },
            "cache": {"ttl_seconds": settings.cache_ttl, "max_items": settings.cache_size},
            "rate_limit": {"per_minute": settings.rate_limit_per_minute},
            "subscription": {
                "free_analyses_per_week": settings.free_analyses_per_week,
                "premium_unlimited": True,
                "stars": {"month": 100, "currency": "XTR", "enabled": True},
            },
            # Имя бота = заголовок Mini App. Отдаём фактическое значение,
            # чтобы расхождение было видно без доступа к логам Render.
            "brand": dict(BRAND_STATE),
        }

    # -- анализ ------------------------------------------------------------

    @app.post("/api/analyze")
    async def analyze(request: Request, payload: AnalyzeRequest):
        init_data = extract_init_data(
            body_value=payload.init_data or payload.initData,
            header_value=request.headers.get("X-Telegram-Init-Data"),
            authorization=request.headers.get("Authorization"),
        )

        is_guest = False
        auth: WebAppAuth | None = None
        if not init_data and settings.allow_browser:
            is_guest = True
            allowed, retry_after = guest_limiter.check(f"guest:{_client_ip(request)}")
            if not allowed:
                return _error(
                    429,
                    "rate_limited",
                    f"Слишком много проверок. Подождите {retry_after} сек.",
                    retry_after=retry_after,
                )
        else:
            try:
                auth = validate_init_data(
                    init_data,
                    settings.bot_token,
                    max_age_seconds=settings.init_data_max_age,
                )
            except InitDataError as exc:
                logger.warning("Отклонён запрос: %s", exc.message)
                return _error(401, exc.code, exc.message)
            allowed, retry_after = limiter.check(f"user:{auth.user_id}")
            if not allowed:
                return _error(
                    429,
                    "rate_limited",
                    f"Слишком много проверок. Подождите {retry_after} сек.",
                    retry_after=retry_after,
                )
            allowed, plan = subscriptions.can_analyze(auth.user_id)
            if not allowed:
                return _error(
                    402,
                    "weekly_limit_reached",
                    f"Бесплатные {settings.free_analyses_per_week} анализов в неделю израсходованы. "
                    "Откройте профиль и активируйте промокод — премиум снимает лимит.",
                    subscription=plan,
                )

        # Формат ссылки проверяем до обращения к Telegram: пользователь
        # получает быстрый 400 даже если анализатор ещё не поднялся.
        try:
            normalize_target(payload.url)
        except InvalidTargetError as exc:
            return _error(exc.http_status, exc.code, exc.message)

        if not settings.analyzer_ready:
            return _error(
                503,
                "analyzer_unavailable",
                "Telegram-клиент не настроен на сервере: задайте API_ID, API_HASH и TELETHON_SESSIONS.",
            )
        if not analyzers:
            # Возможно, контейнер стартовал раньше сети — пробуем догнать на месте.
            await ensure_analyzers(reraise=False)
        a = pick_analyzer()
        if a is None:
            return _error(
                503,
                "analyzer_unavailable",
                "Telegram-клиент ещё подключается. Повторите проверку через 10–20 секунд.",
            )

        try:
            result = await a.analyze(payload.url)
        except AnalyzerError as exc:
            return _error(
                exc.http_status,
                exc.code,
                exc.message,
                retry_after=exc.retry_after,
            )
        except Exception:  # noqa: BLE001
            logger.exception("Ошибка анализа %r", payload.url)
            return _error(500, "internal_error", "Внутренняя ошибка сервера. Попробуйте позже.")

        if is_guest:
            logger.info("analyze by guest (%s): %s", _client_ip(request), payload.url)
        else:
            assert auth is not None
            logger.info(
                "analyze by @%s (%s): %s",
                auth.username or auth.user_id,
                summarize_auth(auth)["name"],
                payload.url,
            )
        report_payload = encode_report(build_report_data(result))
        return {
            "ok": True,
            "data": result,
            "subscription": None if is_guest else subscriptions.commit_analysis(auth.user_id),
            "report": {
                "payload": report_payload,
                "sig": sign_report(report_payload, settings.report_secret),
            },
        }

    @app.get("/api/report/verify")
    async def report_verify(request: Request) -> Any:
        """Проверка подписи гостевого отчёта (без auth)."""
        payload = request.query_params.get("payload", "")
        sig = request.query_params.get("sig", "")
        if not verify_report(payload, sig, settings.report_secret):
            return _error(400, "invalid_report", "Подпись отчёта недействительна.")
        return {"ok": True, "data": decode_report(payload)}

    # -- пакетная проверка --------------------------------------------------

    @app.post("/api/batch")
    async def batch_analyze(request: Request, payload: BatchRequest):
        """Проверяет пачку каналов подряд — сценарий закупщика.

        Ограничения:
          * до 25 ссылок за раз, дубликаты схлопываются;
          * последовательно, а не параллельно: Telegram за параллельные
            запросы отвечает flood_wait и банит сессию;
          * между анализами пауза, квота тратится только за успешные;
          * премиум нужен потому, что пачка — это N анализов сразу.

        Возвращает по каждому каналу либо сводку, либо понятную ошибку.
        Даже если часть упала, отвечаем 200: закупщику нужен весь список,
        а не первая ошибка.
        """

        init_data = extract_init_data(
            body_value=payload.init_data or payload.initData,
            header_value=request.headers.get("X-Telegram-Init-Data"),
            authorization=request.headers.get("Authorization"),
        )
        is_guest = False
        auth: WebAppAuth | None = None
        if not init_data and settings.allow_browser:
            is_guest = True
            allowed, retry_after = guest_limiter.check(f"guest:{_client_ip(request)}")
            if not allowed:
                return _error(
                    429,
                    "rate_limited",
                    f"Слишком много проверок. Подождите {retry_after} сек.",
                    retry_after=retry_after,
                )
        else:
            auth, error = _auth_or_error(request, payload)
            if error is not None:
                return error
            assert auth is not None
            allowed, retry_after = limiter.check(f"batch:{auth.user_id}")
            if not allowed:
                return _error(
                    429,
                    "rate_limited",
                    f"Слишком много пакетных проверок. Подождите {retry_after} сек.",
                    retry_after=retry_after,
                )

        items: list[str] = []
        seen: set[str] = set()
        for raw in payload.urls:
            target = (raw or "").strip()
            if not target:
                continue
            key = target.lower().lstrip("@").replace("https://t.me/", "").replace("t.me/", "")
            if key in seen:
                continue
            seen.add(key)
            items.append(target)

        if not items:
            return _error(400, "empty_batch", "Добавьте хотя бы одну ссылку на канал.")

        if not analyzers:
            await ensure_analyzers(reraise=False)
        if not analyzers:
            return _error(
                503,
                "analyzer_unavailable",
                "Telegram-клиент ещё подключается. Повторите проверку через 10–20 секунд.",
            )

        quota_left: int | None = None
        if not is_guest:
            assert auth is not None
            blocked, plan = subscriptions.can_analyze(auth.user_id)
            if not plan.get("is_premium") and blocked:
                return _error(
                    402,
                    "weekly_limit_reached",
                    f"Бесплатные {settings.free_analyses_per_week} анализов в неделю израсходованы. "
                    "Пакетная проверка доступна с подпиской — она тратит квоту за каждый канал.",
                    subscription=plan,
                )
            # Бесплатному пользователю пачка разрешена в пределах остатка квоты.
            quota_left = None if plan.get("is_premium") else plan.get("left")

        results: list[dict[str, Any]] = []
        subscription_snapshot = None if is_guest else subscriptions.snapshot(auth.user_id)

        for index, target in enumerate(items):
            if quota_left is not None and quota_left <= 0:
                results.append(
                    {
                        "input": target,
                        "ok": False,
                        "error": {
                            "code": "weekly_limit_reached",
                            "message": "Квота на неделю закончилась — канал не проверен.",
                        },
                    }
                )
                continue

            try:
                normalize_target(target)
            except InvalidTargetError as exc:
                results.append(
                    {
                        "input": target,
                        "ok": False,
                        "error": {"code": exc.code, "message": exc.message},
                    }
                )
                continue

            try:
                a = pick_analyzer()
                assert a is not None
                result = await a.analyze(target)
            except AnalyzerError as exc:
                results.append(
                    {
                        "input": target,
                        "ok": False,
                        "error": {
                            "code": exc.code,
                            "message": exc.message,
                            "retry_after": exc.retry_after,
                        },
                    }
                )
                # flood_wait от Telegram: дальше долбить бессмысленно,
                # остальные помечаем как непроверенные.
                if exc.code == "flood_wait":
                    for rest in items[index + 1 :]:
                        results.append(
                            {
                                "input": rest,
                                "ok": False,
                                "error": {
                                    "code": "flood_wait",
                                    "message": "Пропущено: Telegram ограничил частоту запросов.",
                                    "retry_after": exc.retry_after,
                                },
                            }
                        )
                    break
                continue
            except Exception:  # noqa: BLE001
                logger.exception("Пакетная проверка: сбой на %r", target)
                results.append(
                    {
                        "input": target,
                        "ok": False,
                        "error": {"code": "internal_error", "message": "Внутренняя ошибка."},
                    }
                )
                continue

            if not is_guest:
                assert auth is not None
                subscription_snapshot = subscriptions.commit_analysis(auth.user_id)
                if quota_left is not None:
                    quota_left = subscription_snapshot.get("left")

            results.append({"input": target, "ok": True, "data": _batch_summary(result)})

            # Пауза между каналами: щадим лимиты Telegram и ProgressBar (1 CPU).
            if index < len(items) - 1:
                await asyncio.sleep(BATCH_PAUSE_SECONDS)

        ok_count = sum(1 for item in results if item["ok"])
        if is_guest:
            logger.info("batch by guest (%s): %s/%s проверено", _client_ip(request), ok_count, len(results))
        else:
            assert auth is not None
            logger.info(
                "batch by @%s: %s/%s проверено",
                auth.username or auth.user_id,
                ok_count,
                len(results),
            )
        return {
            "ok": True,
            "results": results,
            "ok_count": ok_count,
            "failed_count": len(results) - ok_count,
            "subscription": subscription_snapshot,
        }

    # -- подписка ----------------------------------------------------------

    @app.get("/api/plans")
    async def subscription_plans() -> dict[str, Any]:
        """Витрина тарифов: доступна без initData, это просто прайс."""

        return {
            "ok": True,
            "plans": plans_for_ui(),
            "currency": {"code": "XTR", "label": "звёзды Telegram", "symbol": "★"},
            "free_analyses_per_week": settings.free_analyses_per_week,
        }

    @app.post("/api/checkout")
    async def subscription_checkout(request: Request, payload: CheckoutRequest):
        """Ссылка на оплату звёздами для тарифа из витрины."""

        auth, error = _auth_or_error(request, payload)
        if error is not None:
            return error
        assert auth is not None

        plan = PLAN_BY_CODE.get(payload.plan)
        if plan is None:
            return _error(400, "unknown_plan", "Такого тарифа нет. Обновите страницу.")

        if bot is None:
            return _error(
                503,
                "payments_unavailable",
                "Бот не подключён на сервере: оплата звёздами пока недоступна.",
            )

        try:
            link = await bot.create_invoice_link(
                title=f"Ad Ways Премиум — {plan['title']}",
                description=(
                    f"Анализы без ограничений на {plan['months'] * 30} дней. "
                    f"Тариф {plan['stars']} ★"
                    + (f" вместо {base_price(plan['months'])} ★." if plan["discount"] else ".")
                ),
                payload=build_payload(auth.user_id, payload.plan),
                currency="XTR",
                prices=[
                    {"label": f"Ad Ways Премиум, {plan['title']}", "amount": plan["stars"]}
                ],
                provider_token="",
            )
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось выставить счёт в звёздах (план %s)", payload.plan)
            return _error(
                502,
                "invoice_failed",
                "Telegram не дал выставить счёт. Попробуйте ещё раз через минуту.",
            )

        return {
            "ok": True,
            "plan": payload.plan,
            "price": plan["stars"],
            "currency": "XTR",
            "invoice_url": link,
        }


    def _hydrate_promo(user_id: int, raw: str | None) -> None:
        """Восстанавливает премиум по билету после рестарта сервера.

        Подписки лежат в памяти и переживают деплой только звёздные
        покупки (getStarTransactions). Билет подписывается секретом
        от токена бота: подделать его нельзя, а срок внутри абсолютный.
        """
        if not raw:
            return
        ticket = verify_ticket(
            raw,
            user_id=user_id,
            secret=settings.promo_ticket_secret,
            promocodes=PROMOCODES,
        )
        if ticket is None:
            return
        subscriptions.apply_ticket(
            user_id,
            promo=ticket["promo"],
            forever=ticket["forever"],
            until=ticket["until"],
        )

    def _auth_or_error(request: Request, payload: Any) -> tuple[WebAppAuth | None, JSONResponse | None]:
        """Общая проверка initData для эндпоинтов профиля."""

        init_data = extract_init_data(
            body_value=getattr(payload, "init_data", None) or getattr(payload, "initData", None),
            header_value=request.headers.get("X-Telegram-Init-Data"),
            authorization=request.headers.get("Authorization"),
        )
        try:
            auth = validate_init_data(
                init_data,
                settings.bot_token,
                max_age_seconds=settings.init_data_max_age,
            )
        except InitDataError as exc:
            return None, _error(401, exc.code, exc.message)
        _hydrate_promo(auth.user_id, request.headers.get(TICKET_HEADER))
        return auth, None

    @app.get("/api/subscription")
    async def subscription_state(request: Request):
        auth, error = _auth_or_error(request, None)
        if error is not None:
            return error
        assert auth is not None
        return {"ok": True, "subscription": subscriptions.snapshot(auth.user_id)}

    @app.post("/api/promo")
    async def activate_promo(request: Request, payload: PromoRequest):
        auth, error = _auth_or_error(request, payload)
        if error is not None:
            return error
        assert auth is not None

        # Антибрутфорс: промокоды перебирают, поэтому отдельный лимит.
        allowed, retry_after = limiter.check(f"promo:{auth.user_id}")
        if not allowed:
            return _error(
                429,
                "rate_limited",
                f"Слишком много попыток. Подождите {retry_after} сек.",
                retry_after=retry_after,
            )

        # Повторная активация того же кода после рестарта: память пуста,
        # но билет пользователя всё ещё доказывает, что код уже был им
        # активирован.
        normalized = (payload.code or "").strip().lower().lstrip("@")
        presented = verify_ticket(
            request.headers.get(TICKET_HEADER),
            user_id=auth.user_id,
            secret=settings.promo_ticket_secret,
            promocodes=PROMOCODES,
        )
        if presented is not None and presented["promo"] == normalized:
            return _error(
                400,
                "promo_used",
                "Этот промокод уже активирован.",
                subscription=subscriptions.snapshot(auth.user_id),
            )

        success, message, snapshot = subscriptions.redeem(auth.user_id, payload.code)
        if not success:
            return _error(400, "promo_invalid", message, subscription=snapshot)
        ticket = issue_ticket(
            user_id=auth.user_id,
            promo=snapshot.get("promo_used") or normalized,
            forever=bool(snapshot.get("premium_forever")),
            until=snapshot.get("premium_until"),
            secret=settings.promo_ticket_secret,
        )
        return {
            "ok": True,
            "message": message,
            "subscription": snapshot,
            "promo_ticket": ticket,
        }

    @app.post("/api/overlap")
    async def overlap(request: Request, payload: OverlapRequest):
        if not settings.analyzer_ready:
            return _error(
                503,
                "analyzer_unavailable",
                "Telegram-клиент не настроен на сервере: задайте API_ID, API_HASH и TELETHON_SESSIONS.",
            )
        auth, error = _auth_or_error(request, payload)
        if error is not None:
            return error
        assert auth is not None

        allowed, retry_after = limiter.check(f"overlap:{auth.user_id}")
        if not allowed:
            return _error(
                429,
                "rate_limited",
                f"Слишком много запросов. Подождите {retry_after} сек.",
                retry_after=retry_after,
            )

        targets = []
        for raw in (payload.a, payload.b):
            try:
                targets.append(normalize_target(raw))
            except InvalidTargetError as exc:
                return _error(400, "invalid_target", exc.message)

        if not analyzers:
            return _error(
                503,
                "analyzer_unavailable",
                "Telegram-клиент ещё подключается. Повторите через 10–20 секунд.",
            )

        set_a: set[str] | None = None
        set_b: set[str] | None = None
        for a in analyzers:
            s = a.participant_usernames(targets[0]["key"])
            if s is not None:
                set_a = (set(s) if set_a is None else set_a | s)
            s = a.participant_usernames(targets[1]["key"])
            if s is not None:
                set_b = (set(s) if set_b is None else set_b | s)
        if set_a is None or set_b is None:
            return {
                "ok": True,
                "available": False,
                "reason": (
                    "Пересечение доступно только для чатов: сначала проверьте оба чата "
                    "(у каналов Telegram не отдаёт список подписчиков)."
                ),
                "overlap_percent": None,
            }
        if not set_a or not set_b:
            return {
                "ok": True,
                "available": False,
                "reason": "Не удалось получить usernames участников — оценка пересечения недоступна.",
                "overlap_percent": None,
            }
        if targets[0]["key"] == targets[1]["key"]:
            return {
                "ok": True,
                "available": False,
                "reason": "Один и тот же чат — сравнение невозможно.",
                "overlap_percent": None,
            }

        shared, overlap_percent = _jaccard(set_a, set_b)
        return {
            "ok": True,
            "available": True,
            "overlap_percent": overlap_percent,
            "shared": shared,
            "a_count": len(set_a),
            "b_count": len(set_b),
            "note": (
                f"Оценка по выборке участников (до {settings.participants_limit} на чат) — ориентировочная."
            ),
        }

    # -- слежка 24 часа ----------------------------------------------------

    @app.post("/api/watch")
    async def watch_start(request: Request, payload: WatchRequest):
        auth, error = _auth_or_error(request, payload)
        if error is not None:
            return error
        assert auth is not None

        allowed, retry_after = limiter.check(f"watch:{auth.user_id}")
        if not allowed:
            return _error(
                429,
                "rate_limited",
                f"Слишком много запросов. Подождите {retry_after} сек.",
                retry_after=retry_after,
            )

        if not analyzers:
            await ensure_analyzers(reraise=False)
        ensure_tracker()
        if not analyzers or tracker is None:
            return _error(
                503,
                "analyzer_unavailable",
                "Telegram-клиент ещё подключается. Повторите через 10–20 секунд.",
            )

        try:
            target = normalize_target(payload.url)
        except InvalidTargetError as exc:
            return _error(exc.http_status, exc.code, exc.message)
        if target.get("kind") != "username":
            return _error(400, "invalid_target", "Слежка доступна только для каналов по @username.")

        from telethon import errors
        try:
            a = pick_analyzer()
            assert a is not None
            target_info = await a.watch_target(target["value"])
        except AnalyzerError as exc:
            return _error(
                exc.http_status,
                exc.code,
                exc.message,
                retry_after=exc.retry_after,
            )
        except errors.FloodWaitError as exc:
            return _error(
                429,
                "flood_wait",
                f"Telegram просит подождать {exc.seconds} сек.",
                retry_after=exc.seconds,
            )
        except errors.ChannelPrivateError:
            return _error(403, "private_target", "Канал приватный — слежка недоступна.")
        except (errors.UsernameNotOccupiedError, errors.UsernameInvalidError, ValueError):
            return _error(404, "not_found", "Канал не найден. Проверьте @username.")
        except Exception:  # noqa: BLE001
            logger.exception("Слежка: не удалось получить %r", payload.url)
            return _error(404, "not_found", "Не удалось найти канал. Проверьте @username.")

        is_premium = bool(subscriptions.snapshot(auth.user_id).get("is_premium"))
        ok, message = tracker.add(
            auth.user_id,
            is_premium,
            channel_id=target_info["channel_id"],
            access_hash=target_info["access_hash"],
            post_id=target_info["post_id"],
            title=target_info["title"],
            username=target_info["username"],
        )
        if not ok:
            return JSONResponse(
                {"ok": False, "message": message, "active": tracker.active_count(auth.user_id)},
                status_code=409,
            )
        return {"ok": True, "message": message, "active": tracker.active_count(auth.user_id)}

    @app.get("/api/watch/status")
    async def watch_status(request: Request):
        auth, error = _auth_or_error(request, None)
        if error is not None:
            return error
        assert auth is not None
        watches = tracker.snapshot(auth.user_id) if tracker is not None else []
        active = tracker.active_count(auth.user_id) if tracker is not None else 0
        return {"ok": True, "watches": watches, "active": active}

    # -- webhook бота ------------------------------------------------------

    @app.post("/webhook")
    async def webhook(request: Request):
        if bot is None or dispatcher is None:
            return JSONResponse({"ok": False, "error": "bot disabled"}, status_code=503)

        if settings.webhook_secret:
            provided = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            if provided != settings.webhook_secret:
                logger.warning("Вебхук: неверный secret token")
                return JSONResponse({"ok": False, "error": "forbidden"}, status_code=403)

        try:
            update = await request.json()
        except ValueError:
            return JSONResponse({"ok": False, "error": "invalid json"}, status_code=400)

        try:
            await dispatcher.feed_webhook_update(bot, update, _timeout=25)
        except Exception:  # noqa: BLE001
            logger.exception("Ошибка обработки апдейта")
            # Возвращаем 200, чтобы Telegram не зациклил повторную доставку.
        return {"ok": True}

    # -- статика Mini App (для локальной проверки; в проде — GitHub Pages) --

    if settings.serve_frontend and FRONTEND_DIR.exists():
        from fastapi.staticfiles import StaticFiles

        app.mount("/app", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
        logger.info("Статика Mini App раздаётся с /app (%s)", FRONTEND_DIR)

    return app


app = create_app()
