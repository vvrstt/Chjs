"""Конфигурация приложения из переменных окружения / .env.

Render передаёт все настройки через переменные окружения. Локально удобно
держать их в ``backend/.env``. Конфиг намеренно не падает при неполных
данных: сервис должен подниматься и отвечать на /health даже с пустым
BOT_TOKEN — иначе Render будет бесконечно перезапускать контейнер.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR.parent / "frontend"

_BOT_TOKEN_RE = r"^\d{4,}:[A-Za-z0-9_-]{30,}$"


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        logging.getLogger("chjs.config").warning(
            "Переменная %s должна быть числом, получено %r — использую %s", name, raw, default
        )
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = _env(name).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _origin(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return None


def _derive_webhook_secret(bot_token: str) -> str:
    """Детерминированный секрет вебхука, если WEBHOOK_SECRET не задан.

    Должен переживать перезапуски контейнера, поэтому не random.
    """
    if not bot_token:
        return ""
    return hmac.new(
        bot_token.encode(), b"chjs-webhook-v1", hashlib.sha256
    ).hexdigest()[:48]


@dataclass
class Settings:
    bot_token: str = ""
    api_id: int = 0
    api_hash: str = ""
    telethon_sessions: list[str] = field(default_factory=list)
    webapp_url: str = ""
    render_external_url: str = ""
    webhook_secret: str = ""
    extra_origins: list[str] = field(default_factory=list)
    posts_limit: int = 3000
    window_days: int = 90
    participants_limit: int = 300
    cache_ttl: int = 3600
    cache_size: int = 100
    request_timeout: int = 45
    init_data_max_age: int = 86400
    rate_limit_per_minute: int = 20
    # Гостевой доступ из браузера без Telegram initData.
    allow_browser: bool = True
    browser_rate_limit_per_minute: int = 5
    serve_frontend: bool = False
    disable_bot: bool = False
    log_level: str = "INFO"
    # Подписка: сколько анализов даём бесплатно за неделю.
    free_analyses_per_week: int = 20
    # Сколько анализов выполняем параллельно (Telegram любит FloodWait).
    analysis_concurrency: int = 2

    # -- жизненный цикл ----------------------------------------------------

    @classmethod
    def load(cls) -> Settings:
        for candidate in (BASE_DIR / ".env", Path.cwd() / ".env"):
            if candidate.exists():
                load_dotenv(candidate, override=False)

        bot_token = _env("BOT_TOKEN")
        api_id = _env_int("API_ID", 0)
        api_hash = _env("API_HASH")
        sessions = [s.strip() for s in _env("TELETHON_SESSIONS").split(",") if s.strip()]
        if not sessions:
            single = _env("TELETHON_SESSION")
            if single:
                sessions = [single]
        webapp_url = _env("WEBAPP_URL").rstrip("/")
        render_url = _env("RENDER_EXTERNAL_URL").rstrip("/")

        extra = []
        for chunk in _env("CORS_EXTRA_ORIGINS").split(","):
            origin = _origin(chunk.strip())
            if origin:
                extra.append(origin)

        settings = cls(
            bot_token=bot_token,
            api_id=api_id,
            api_hash=api_hash,
            telethon_sessions=sessions,
            webapp_url=webapp_url,
            render_external_url=render_url,
            webhook_secret=_env("WEBHOOK_SECRET") or _derive_webhook_secret(bot_token),
            extra_origins=extra,
            posts_limit=_env_int("POSTS_LIMIT", 3000),
            window_days=_env_int("WINDOW_DAYS", 90),
            participants_limit=_env_int("PARTICIPANTS_LIMIT", 300),
            cache_ttl=_env_int("CACHE_TTL_SECONDS", 3600),
            cache_size=_env_int("CACHE_MAX_ITEMS", 100),
            request_timeout=_env_int("TELEGRAM_REQUEST_TIMEOUT", 45),
            init_data_max_age=_env_int("INIT_DATA_MAX_AGE", 86400),
            rate_limit_per_minute=_env_int("RATE_LIMIT_PER_MINUTE", 20),
            allow_browser=_env_bool("ALLOW_BROWSER", True),
            browser_rate_limit_per_minute=_env_int("BROWSER_RATE_LIMIT_PER_MINUTE", 5),
            serve_frontend=_env_bool("SERVE_FRONTEND", False),
            disable_bot=_env_bool("DISABLE_BOT", False),
            free_analyses_per_week=_env_int("FREE_ANALYSES_PER_WEEK", 20),
            analysis_concurrency=_env_int("ANALYSIS_CONCURRENCY", 2),
            log_level=_env("LOG_LEVEL", "INFO").upper(),
        )
        return settings

    # -- проверки ----------------------------------------------------------

    @property
    def bot_ready(self) -> bool:
        import re

        return bool(re.match(_BOT_TOKEN_RE, self.bot_token)) and not self.disable_bot

    @property
    def analyzer_ready(self) -> bool:
        return bool(self.api_id and self.api_hash and self.telethon_sessions)

    @property
    def webapp_ready(self) -> bool:
        return self.webapp_url.startswith("https://")

    @property
    def cors_origins(self) -> list[str]:
        origins: list[str] = []
        origin = _origin(self.webapp_url)
        if origin:
            origins.append(origin)
        for extra in self.extra_origins:
            if extra not in origins:
                origins.append(extra)
        # Удобство локальной разработки: фронтенд и бэкенд на разных портах.
        for dev in ("http://localhost:8000", "http://127.0.0.1:8000", "http://localhost:3000"):
            if dev not in origins:
                origins.append(dev)
        return origins

    @property
    def promo_ticket_secret(self) -> str:
        """Секрет билетов промокода.

        Детерминирован от токена бота (как вебхук-секрет): переживает
        рестарты контейнера и не хранится в отдельной переменной.
        """
        if not self.bot_token:
            return ""
        return hmac.new(
            self.bot_token.encode(), b"chjs-promo-ticket-v1", hashlib.sha256
        ).hexdigest()

    @property
    def report_secret(self) -> str:
        """Секрет гостевых отчётов (HMAC-подпись stateless-ссылки)."""
        if not self.bot_token:
            return ""
        return hmac.new(
            self.bot_token.encode(), b"chjs-report-v1", hashlib.sha256
        ).hexdigest()

    @property
    def webhook_url(self) -> str | None:
        if not self.render_external_url.startswith("https://"):
            return None
        return f"{self.render_external_url}/webhook"

    def problems(self) -> list[str]:
        items: list[str] = []
        if not self.bot_token:
            items.append("BOT_TOKEN не задан — бот и вебхук отключены.")
        elif not self.bot_ready:
            items.append("BOT_TOKEN не похож на токен Telegram (ожидается 123456:AA...).")
        if not self.api_id or not self.api_hash:
            items.append("API_ID/API_HASH не заданы — анализ Telegram недоступен.")
        if not self.telethon_sessions:
            items.append(
                "TELETHON_SESSIONS не заданы (список сессий через запятую) — запустите generate_session.py и добавьте строки в Render."
            )
        if not self.webapp_ready:
            items.append(
                "WEBAPP_URL не задан или не https — кнопка Mini App и CORS не будут работать."
            )
        if not self.webhook_url:
            items.append(
                "RENDER_EXTERNAL_URL не задан — вебхук не будет установлен автоматически."
            )
        return items

    def log_problems(self) -> None:
        logger = logging.getLogger("chjs.config")
        for problem in self.problems():
            logger.warning("Конфигурация: %s", problem)

    def public_status(self) -> dict[str, object]:
        return {
            "bot_configured": self.bot_ready,
            "analyzer_configured": self.analyzer_ready,
            "webapp_configured": self.webapp_ready,
            "webhook_configured": bool(self.webhook_url),
            "posts_limit": self.posts_limit,
            "window_days": self.window_days,
            "cache_ttl_seconds": self.cache_ttl,
        }


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
    # Telethon и aiogram любят спамить на DEBUG — оставляем предупреждения.
    logging.getLogger("telethon").setLevel(logging.WARNING)
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
