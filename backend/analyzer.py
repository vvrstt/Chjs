"""Ядро анализа Telegram-каналов и чатов.

Модуль намеренно не использует pandas/numpy: все расчёты выполняются на
стандартной библиотеке (statistics, math) — это критично для бесплатного
Render-инстанса с 512 MB RAM.

Что делает модуль:
  * нормализует входную ссылку (@username, t.me/..., t.me/+invite);
  * резолвит сущность через Telethon (только метаданные, без скачивания медиа);
  * собирает статистику последних N постов;
  * для чатов — оценивает выборку участников (фото/username/удалённые/боты);
  * считает риск накрутки 0–100 с текстовым пояснением каждого признака;
  * кэширует результаты в памяти (TTLCache, 100 записей, 15 минут).
"""

from __future__ import annotations

import asyncio
import logging
import re
import statistics
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from cachetools import TTLCache
from telethon import TelegramClient, errors
from telethon.sessions import StringSession
from telethon.tl.functions.channels import GetFullChannelRequest
from telethon.tl.functions.messages import CheckChatInviteRequest, GetFullChatRequest
from telethon.tl.functions.users import GetFullUserRequest

from telethon.tl.types import (
    Channel,
    ChannelForbidden,
    Chat,
    ChatForbidden,
    ChatInvite,
    ChatInviteAlready,
    ChatInvitePeek,
    ChatReactionsNone,
    MessageEmpty,
    MessageService,
    User,
)

try:  # поддержка и пакетного импорта (backend.analyzer), и плоского (analyzer)
    from .traffic import analyze_ad_load, build_trend, cpc_benchmark, detect_ad, merge_into_ad
except ImportError:  # pragma: no cover - зависит от способа запуска
    from traffic import analyze_ad_load, build_trend, cpc_benchmark, detect_ad, merge_into_ad
try:  # поддержка и пакетного импорта (backend.analyzer), и плоского (analyzer)
    from .themes import _category, _normalize, _score_text, auto_ctr, classify as classify_theme
except ImportError:  # pragma: no cover - зависит от способа запуска
    from themes import _category, _normalize, _score_text, auto_ctr, classify as classify_theme

logger = logging.getLogger("chjs.analyzer")

RISK_LOW_MAX = 29
RISK_MEDIUM_MAX = 59

# Окно анализа по дате, а не по числу постов.
#
# Почему так: в новостных пабликах 50 постов — это 2–3 дня, и накрутка
# месячной давности в выборку просто не попадает. Смотрим 90 дней, а если
# постов слишком мало для статистики — расширяем до 180.
WINDOW_DAYS = 90
FALLBACK_WINDOW_DAYS = 180
MIN_POSTS_FOR_WINDOW = 10
SLICE_DAYS = 30
# Три среза по 30 дней: свежий месяц, прошлый, позапрошлый.
SLICE_COUNT = 3
# Пост «зрелый», если ему больше недели: у свежих просмотры ещё не набраны,
# и они занижают медиану охвата.
MATURE_AFTER_DAYS = 7

# Сегменты каналов по размеру и пороги скоринга (значения — % или доли).
TIERS: dict[str, dict[str, Any]] = {
    "micro":  {"er_normal": (25.0, 70.0), "er_dead": 10.0, "er_suspicion": 85.0, "cv_shelf": 12.0, "velocity": 75.0, "ratio": 15.0},
    "medium": {"er_normal": (12.0, 35.0), "er_dead": 5.0,  "er_suspicion": 50.0, "cv_shelf": 8.0,  "velocity": 65.0, "ratio": 25.0},
    "large":  {"er_normal": (5.0, 20.0),  "er_dead": 2.5,  "er_suspicion": 30.0, "cv_shelf": 5.0,  "velocity": 55.0, "ratio": 40.0},
}


def _tier(subscribers: int | None) -> str:
    """Сегмент канала по числу подписчиков: micro / medium / large."""
    if not subscribers or subscribers < 5000:
        return "micro"
    if subscribers <= 50000:
        return "medium"
    return "large"


TYPE_LABELS = {
    "channel": "Канал",
    "supergroup": "Супергруппа",
    "group": "Группа",
    "user": "Пользователь",
}


# Что вообще можно посчитать для каждого типа ресурса.
#
# Каналы и чаты принципиально разные: в канале просмотры — это охват поста
# среди подписчиков (по ним считают ER), а в чате просмотры — это сколько
# участников пролистало ленту, к числу участников они отношения не имеют.
# Поэтому фронтенд не должен рисовать «ER чата»: для чатов er_percent = None,
# а сигналы про «низкий ER» и «ноль реакций» отключаются (см. _post_signals).
CAPABILITIES = {
    "channel": {
        "has_subscribers": True,
        "has_views": True,
        "has_reactions": True,
        "has_er": True,
        "has_reach": True,
        "subscriber_label": "Подписчики",
        "views_label": "Охват постов",
    },
    "supergroup": {
        "has_subscribers": False,
        "has_views": True,
        "has_reactions": True,
        "has_er": False,
        "has_reach": False,
        "subscriber_label": "Участники",
        "views_label": "Просмотры сообщений",
    },
    "group": {
        "has_subscribers": False,
        "has_views": True,
        "has_reactions": True,
        "has_er": False,
        "has_reach": False,
        "subscriber_label": "Участники",
        "views_label": "Просмотры сообщений",
    },
    "user": {
        "has_subscribers": False,
        "has_views": False,
        "has_reactions": False,
        "has_er": False,
        "has_reach": False,
        "subscriber_label": None,
        "views_label": None,
    },
}


def _capabilities(kind: str) -> dict[str, Any]:
    """Копия флагов для конкретного типа ресурса (чтобы клиент не мог их менять)."""

    return dict(CAPABILITIES.get(kind, CAPABILITIES["user"]))

# ---------------------------------------------------------------------------
# Ошибки
# ---------------------------------------------------------------------------


class AnalyzerError(Exception):
    """Ошибка, которую можно безопасно показать пользователю Mini App."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "analyzer_error",
        http_status: int = 400,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status
        self.retry_after = retry_after


class InvalidTargetError(AnalyzerError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="invalid_target", http_status=400)


class TargetNotFoundError(AnalyzerError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="not_found", http_status=404)


class PrivateTargetError(AnalyzerError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="private_target", http_status=403)


class SessionInvalidError(AnalyzerError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="telegram_unauthorized", http_status=503)


class ServiceUnavailableError(AnalyzerError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="telegram_unavailable", http_status=503)


# ---------------------------------------------------------------------------
# Нормализация входных ссылок
# ---------------------------------------------------------------------------

_TME_HOSTS = {
    "t.me",
    "www.t.me",
    "telegram.me",
    "www.telegram.me",
    "telegram.dog",
    "www.telegram.dog",
    "tele.gs",
    "www.tele.gs",
}
_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{2,31}$")
_INVITE_RE = re.compile(r"^[A-Za-z0-9_-]{5,64}$")


def normalize_target(raw: str) -> dict[str, str]:
    """Приводит пользовательский ввод к username или invite-hash.

    Поддерживаются: ``@user``, ``user``, ``t.me/user``, ``https://t.me/user``,
    ``t.me/s/user``, ``t.me/+hash``, ``t.me/joinchat/hash``,
    ``tg://resolve?domain=user``. Всё остальное отклоняется.
    """

    value = (raw or "").strip()
    if not value:
        raise InvalidTargetError("Введите ссылку на канал или чат.")
    if len(value) > 512:
        raise InvalidTargetError("Слишком длинная ссылка.")

    # tg://resolve?domain=name / tg://join?invite=hash
    if value.lower().startswith("tg://"):
        parsed = urlparse(value)
        query = parse_qs(parsed.query)
        if "domain" in query and query["domain"]:
            value = "@" + query["domain"][0]
        elif "invite" in query and query["invite"]:
            value = "https://t.me/+" + query["invite"][0]
        else:
            raise InvalidTargetError("Неподдерживаемая tg:// ссылка.")

    if value.startswith("@"):
        username = value[1:].strip("/")
        return _username_target(username)

    # t.me/... без схемы
    if "://" not in value:
        lowered = value.lower()
        for host in ("t.me/", "telegram.me/", "telegram.dog/", "tele.gs/", "www.t.me/"):
            if lowered.startswith(host):
                value = "https://" + value
                break

    if "://" in value:
        parsed = urlparse(value)
        if parsed.scheme.lower() not in ("http", "https"):
            raise InvalidTargetError("Поддерживаются только http(s)-ссылки t.me.")
        host = (parsed.hostname or "").lower()
        if host not in _TME_HOSTS:
            raise InvalidTargetError(
                "Поддерживаются ссылки вида t.me/username или t.me/+invite_hash."
            )
        segments = [unquote(part) for part in parsed.path.split("/") if part]
        if not segments:
            raise InvalidTargetError("В ссылке нет имени канала.")
        if segments[0] in ("c", "addstickers", "addemoji", "socks", "proxy", "share", "iv"):
            raise InvalidTargetError(
                "Такая ссылка не поддерживается. Укажите @username или t.me/+invite_hash."
            )
        if segments[0] == "s" and len(segments) > 1:
            segments = segments[1:]
        if segments[0].startswith("+"):
            return _invite_target(segments[0][1:])
        if segments[0] == "joinchat":
            if len(segments) < 2:
                raise InvalidTargetError("В invite-ссылке нет хэша.")
            return _invite_target(segments[1])
        return _username_target(segments[0].lstrip("@"))

    # Просто username без @
    if not value or any(ch.isspace() for ch in value):
        raise InvalidTargetError("Не удалось распознать ссылку. Пример: @durov.")
    return _username_target(value)


def _username_target(username: str) -> dict[str, str]:
    username = username.strip()
    if not _USERNAME_RE.match(username):
        raise InvalidTargetError(
            "Некорректный username. Он может содержать латиницу, цифры и _."
        )
    username = username.lower()
    return {
        "kind": "username",
        "value": username,
        "key": "@" + username,
        "display": "@" + username,
    }


def _invite_target(invite_hash: str) -> dict[str, str]:
    invite_hash = invite_hash.strip().strip("/")
    if not _INVITE_RE.match(invite_hash):
        raise InvalidTargetError("Некорректный invite-хэш в ссылке.")
    return {
        "kind": "invite",
        "value": invite_hash,
        "key": "invite:" + invite_hash,
        "display": "t.me/+" + invite_hash,
    }


# ---------------------------------------------------------------------------
# Сессия Telethon с ограниченным кэшем сущностей (экономия RAM)
# ---------------------------------------------------------------------------


class BoundedStringSession(StringSession):
    """StringSession, которая не даёт кэшу сущностей разрастись.

    ``entity_cache_limit`` у TelegramClient ограничивает только кэш
    обработчика обновлений. Так как обновления нам не нужны, дополнительно
    подчищаем ``session._entities`` — это сотни байт на сущность и главный
    источник роста памяти Telethon.
    """

    def __init__(self, session_string: str, max_entities: int = 64) -> None:
        super().__init__(session_string)
        self._max_entities = max_entities

    def process_entities(self, tlo: Any) -> None:  # noqa: D401 - родительский API
        super().process_entities(tlo)
        if len(self._entities) > self._max_entities:
            self._entities.clear()


# ---------------------------------------------------------------------------
# Модель сигнала риска
# ---------------------------------------------------------------------------


@dataclass
class Signal:
    code: str
    title: str
    detail: str
    points: int
    severity: str  # low | medium | high

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "title": self.title,
            "detail": self.detail,
            "points": self.points,
            "severity": self.severity,
        }


def _signal(code: str, title: str, detail: str, points: int, severity: str) -> Signal:
    return Signal(code=code, title=title, detail=detail, points=points, severity=severity)


# ---------------------------------------------------------------------------
# Форматирование для текстовых пояснений
# ---------------------------------------------------------------------------


def _num(value: float | int | None) -> str:
    if value is None:
        return "—"
    return f"{round(value):,}".replace(",", " ")


def _pct(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{value:.{digits}f}%".replace(".", ",")


def _plural(number: int, one: str, few: str, many: str) -> str:
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many


def _wait_human(seconds: int | None) -> str:
    seconds = int(seconds or 0)
    if seconds < 60:
        return f"{seconds} сек"
    if seconds < 3600:
        return f"{seconds // 60} мин"
    return f"{seconds // 3600} ч"


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


_CYRILLIC_RE = re.compile(r"[а-яё]", re.IGNORECASE)
_LATIN_RE = re.compile(r"[a-z]", re.IGNORECASE)


def _text_language(text: str) -> str | None:
    """'ru'/'en'/'other' по соотношению кириллицы и латиницы, иначе None."""
    cyr = len(_CYRILLIC_RE.findall(text or ""))
    lat = len(_LATIN_RE.findall(text or ""))
    total = cyr + lat
    if total == 0:
        return None
    if cyr / total >= 0.5:
        return "ru"
    if lat / total >= 0.7:
        return "en"
    return "other"


def _language_distribution(samples: list[str | None]) -> dict[str, float] | None:
    """Доли языков (в %) по списку текстов. None, если определить не удалось."""
    counts: dict[str, int] = {}
    for sample in samples:
        lang = _text_language(sample or "")
        if lang:
            counts[lang] = counts.get(lang, 0) + 1
    total = sum(counts.values())
    if not total:
        return None
    return {k: round(v / total * 100, 1) for k, v in counts.items()}


def _safe_date(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _date_str(value: datetime | None) -> str | None:
    return value.date().isoformat() if value else None


_MENTION_RE = re.compile(r"@([a-zA-Z][a-zA-Z0-9_]{3,31})")
_CONTACT_HINTS = ("реклама", "менеджер", "сотрудничество", "по вопросам", "прайс", "админ")


def _extract_contact(about: str, own_username: str | None) -> str | None:
    """@username менеджера по рекламе из about (рядом с ключевыми словами), иначе None."""
    text = about or ""
    own = (own_username or "").lstrip("@").lower()
    lowered = text.lower()
    for hint in _CONTACT_HINTS:
        idx = lowered.find(hint)
        if idx != -1:
            window = text[max(0, idx - 80): idx + 120]
            for m in _MENTION_RE.finditer(window):
                name = m.group(1)
                if name.lower() != own:
                    return "@" + name
    return None


# ---------------------------------------------------------------------------
# Скоринг (чистые функции — легко тестируются без сети)
# ---------------------------------------------------------------------------


def _flag_signals(entity: dict[str, Any]) -> list[Signal]:
    signals: list[Signal] = []
    if entity.get("scam"):
        signals.append(
            _signal(
                "scam_flag",
                "Telegram помечает ресурс как скам",
                "Официальный флаг scam в метаданных Telegram. "
                "Такие ресурсы часто продают подписчиков и просмотры.",
                35,
                "high",
            )
        )
    if entity.get("fake"):
        signals.append(
            _signal(
                "fake_flag",
                "Telegram помечает ресурс как фейк",
                "Официальный флаг fake в метаданных Telegram. "
                "Ресурс маскируется под известный бренд или канал.",
                35,
                "high",
            )
        )
    if entity.get("restricted"):
        signals.append(
            _signal(
                "restricted_flag",
                "На ресурс наложены ограничения Telegram",
                "Часть функций может быть ограничена модерацией Telegram. "
                "Это косвенный, но заметный сигнал риска.",
                10,
                "medium",
            )
        )
    return signals


def _post_signals(
    kind: str,
    stats: dict[str, Any],
    *,
    subscribers: int | None,
    reactions_enabled: bool | None,
    comments_enabled: bool,
    is_chat: bool = False,
    theme_code: str | None = None,
) -> list[Signal]:
    signals: list[Signal] = []
    avg_views = stats.get("avg_views")
    posts_with_views = stats.get("posts_with_views") or 0
    cv = stats.get("cv_percent")
    # В чатах просмотры ≠ охват подписчиков, реакции часто отключены админами,
    # а сообщения пишут сами участники. Сигналы про ER и «ноль реакций при
    # тысячах просмотров» там дают ложные срабатывания — отключаем их.

    if not avg_views or posts_with_views < 3:
        return signals

    # 1. Аномально низкий/высокий ER (только для каналов).
    if kind == "channel" and subscribers and subscribers >= 300:
        er = stats.get("er_percent")
        if er is not None:
            tier = _tier(subscribers)
            t = TIERS[tier]
            normal_low, normal_high = t["er_normal"]
            dead, suspicion = t["er_dead"], t["er_suspicion"]
            # Поправка на высокочастотные каналы: >15 постов/день -> пороги ниже в 1.5 раза.
            if (stats.get("posts_per_day") or 0) > 15:
                normal_low /= 1.5
                dead /= 1.5
                normal_high /= 1.5
                suspicion /= 1.5
            if er < dead:
                signals.append(_signal("er_dead", "Мёртвый охват", f"ER {_pct(er,2)} при {_num(subscribers)} подписчиках — ниже порога «мёртвой» аудитории для {tier}-сегмента ({_pct(dead,1)}). Похоже на массовую накрутку подписчиков.", 28, "high"))
            elif er < normal_low:
                signals.append(_signal("er_low", "Низкий охват", f"ER {_pct(er,2)} ниже нормы для {tier}-сегмента (норма {_pct(normal_low,1)}–{_pct(normal_high,1)}).", 16, "medium"))
            elif er > suspicion:
                signals.append(_signal("er_spike", "Аномально высокий охват", f"ER {_pct(er,0)} выше порога подозрения {_pct(suspicion,0)} для {tier}-сегмента — возможна накрутка просмотров.", 18, "high"))

    # 2. Слишком ровные просмотры / аномальные скачки.
    if posts_with_views >= 8 and cv is not None:
        if cv < 3:
            signals.append(
                _signal(
                    "flat_views",
                    "Практически одинаковые просмотры",
                    f"Коэффициент вариации {_pct(cv)} — просмотры почти не меняются "
                    "от поста к посту. Живая аудитория так себя не ведёт: это похоже "
                    "на программную накрутку или ботов.",
                    25,
                    "high",
                )
            )
        elif cv < 8:
            signals.append(
                _signal(
                    "uniform_views",
                    "Подозрительно ровные просмотры",
                    f"Коэффициент вариации {_pct(cv)}: разброс просмотров слишком мал "
                    "для органического трафика.",
                    18,
                    "medium",
                )
            )
        elif cv < 15:
            signals.append(
                _signal(
                    "low_variance_views",
                    "Низкая вариативность просмотров",
                    f"Коэффициент вариации {_pct(cv)} ниже обычного. "
                    "Стоит проверить источники трафика.",
                    9,
                    "low",
                )
            )

    outliers = stats.get("outlier_posts") or 0
    max_to_median = stats.get("max_to_median") or 0
    if posts_with_views >= 8 and outliers and max_to_median >= 3:
        signals.append(
            _signal(
                "view_spikes",
                "Резкие скачки просмотров",
                f"{outliers} {_plural(outliers, 'пост', 'поста', 'постов')} выбиваются из ряда "
                f"(выброс по z-score): максимум {_num(stats.get('max_views'))} против медианы "
                f"{_num(stats.get('median_views'))}. Один вирусный пост — норма, "
                "но серия скачков часто означает докупку просмотров.",
                8,
                "medium",
            )
        )

    # 3. Нет реакций/комментариев при больших просмотрах.
    avg_reactions = stats.get("avg_reactions") or 0
    reactions_per_1000 = avg_reactions / avg_views * 1000 if avg_views else 0

    if not is_chat and reactions_enabled is not False and avg_views >= 1000:
        if avg_reactions == 0 and avg_views >= 2000:
            signals.append(
                _signal(
                    "zero_reactions",
                    "Ноль реакций при тысячах просмотров",
                    f"В среднем {_num(avg_views)} просмотров на пост и ни одной реакции. "
                    "Даже у узких каналов реакции обычно есть — их отсутствие "
                    "нередко сопровождает накрученные просмотры.",
                    18,
                    "high",
                )
            )
        elif reactions_per_1000 < 0.5 and avg_views >= 3000:
            signals.append(
                _signal(
                    "very_low_reactions",
                    "Крайне мало реакций на охват",
                    f"{reactions_per_1000:.2f} реакции на 1000 просмотров. "
                    "Аудитория почти не вовлекается в контент.",
                    12,
                    "medium",
                )
            )
        elif reactions_per_1000 < 1.5 and avg_views >= 5000:
            signals.append(
                _signal(
                    "low_reactions",
                    "Низкая реакция аудитории",
                    f"Всего {reactions_per_1000:.2f} реакции на 1000 просмотров — "
                    "ниже типичного уровня для активных каналов.",
                    6,
                    "low",
                )
            )

    avg_comments = stats.get("avg_comments") or 0
    if not is_chat and comments_enabled and avg_views >= 5000 and avg_comments == 0:
        signals.append(
            _signal(
                "no_comments",
                "Нет комментариев при большом охвате",
                f"У канала подключено обсуждение, но в среднем 0 комментариев "
                f"при {_num(avg_views)} просмотрах. Похоже на имитацию активности.",
                8,
                "low",
            )
        )

    # 4. Сегментные антифрод-сигналы (только для каналов).
    if kind == "channel":
        tier = _tier(subscribers)
        t = TIERS[tier]
        cv_mature = stats.get("cv_mature_percent")
        if posts_with_views >= 10 and cv_mature is not None and cv_mature < t["cv_shelf"]:
            signals.append(
                _signal(
                    "cv_shelf",
                    "Ровная «полка» просмотров",
                    f"Коэффициент вариации зрелых постов {_pct(cv_mature)} — ниже порога "
                    f"{_pct(t['cv_shelf'])} для {tier}-сегмента. Живая аудитория так ровно не смотрит.",
                    30,
                    "high",
                )
            )

        fastest = stats.get("fastest_hour_share")
        if fastest is not None and fastest > t["velocity"]:
            signals.append(
                _signal(
                    "fast_hour",
                    "Подозрительно быстрый набор охвата",
                    f"Пост младше часа уже набрал {_pct(fastest,0)} медианного охвата "
                    f"(порог {_pct(t['velocity'],0)}).",
                    35,
                    "high",
                )
            )

        ratio = stats.get("reactions_per_repost")
        if reactions_per_1000 > 15 and ratio is not None:
            threshold = t["ratio"]
            # В крипте/инвестициях/бизнесе репостов меньше по природе ниши.
            if theme_code in {"crypto", "invest", "business"}:
                threshold /= 2
            if ratio > threshold:
                signals.append(
                    _signal(
                        "reactions_reposts_ratio",
                        "Реакций много, репостов мало",
                        f"На 1 репост приходится {ratio:.0f} реакций (порог {threshold:g}) — "
                        "похоже на докупленные реакции.",
                        10,
                        "medium",
                    )
                )

    return signals


def _copy_paste_reaction_signal(posts: list[dict[str, Any]]) -> Signal | None:
    """5+ подряд постов с одинаковым набором эмодзи и расхождением пропорций <10%."""
    run_length = 0
    previous: dict[str, float] | None = None
    for post in posts:
        raw = post.get("reaction_emojis") or {}
        total = sum(raw.values())
        profile = {emoji: count / total for emoji, count in raw.items()} if total > 0 else None
        if profile is None:
            run_length = 0
            previous = None
            continue
        similar = (
            previous is not None
            and set(profile) == set(previous)
            and max(abs(profile[emoji] - previous[emoji]) for emoji in profile) < 0.10
        )
        if similar:
            run_length += 1
        else:
            run_length = 1
        previous = profile
        if run_length >= 5:
            return _signal(
                "reaction_packets",
                "Копипаст-пакеты реакций",
                f"Подряд {run_length} постов имеют одинаковый набор эмодзи и почти "
                "не меняющиеся пропорции реакций — похоже на закупленные пакеты реакций.",
                25,
                "high",
            )
    return None


def _reach_step_signal(posts: list[dict[str, Any]]) -> Signal | None:
    """Медиана 10 новых зрелых постов > 200% от медианы постов старше 14 дней."""
    now = datetime.now(timezone.utc)
    cutoff_7 = now - timedelta(days=MATURE_AFTER_DAYS)
    cutoff_14 = now - timedelta(days=14)
    new_posts: list[tuple[datetime, float]] = []
    old_views: list[float] = []
    for post in posts:
        date = _safe_date(post.get("date"))
        views = post.get("views")
        if date is None or views is None:
            continue
        if cutoff_14 < date <= cutoff_7:
            new_posts.append((date, views))
        elif date <= cutoff_14:
            old_views.append(views)
    if not new_posts or not old_views:
        return None
    new_views = [views for _, views in sorted(new_posts, key=lambda item: item[0], reverse=True)[:10]]
    new_median = statistics.median(new_views)
    old_median = statistics.median(old_views)
    if old_median > 0 and new_median > 2.0 * old_median:
        return _signal(
            "reach_step",
            "Резкая ступенька охвата",
            f"Медиана свежих зрелых постов ({_num(new_median)}) более чем вдвое выше "
            f"медианы постов старше 14 дней ({_num(old_median)}) — охват резко вырос.",
            20,
            "medium",
        )
    return None


def _theme_shift_signal(posts: list[dict[str, Any]], theme_code: str | None) -> Signal | None:
    """Смена тематики: категория 5 самых старых постов отличается от категории 5 новых."""
    dated = [
        post
        for post in posts
        if post.get("date") is not None and (post.get("text") or "").strip()
    ]
    if len(dated) < 10:
        return None
    ordered = sorted(dated, key=lambda post: post["date"])
    old_scores = _score_text(" ".join(post.get("text") or "" for post in ordered[:5]))
    new_scores = _score_text(" ".join(post.get("text") or "" for post in ordered[-5:]))
    if not old_scores or not new_scores:
        return None
    old_top = max(old_scores, key=old_scores.get)
    new_top = max(new_scores, key=new_scores.get)
    if old_top == new_top:
        return None
    if theme_code and new_top != theme_code:
        return None
    return _signal(
        "theme_shift",
        "Канал сменил тематику",
        f"Старые посты относятся к тематике «{_category(old_top)['label']}», "
        f"свежие — к «{_category(new_top)['label']}»: "
        "прежняя аудитория могла «остыть», а охват — просесть.",
        15,
        "medium",
    )


SCAM_AD_WORDS = (
    "казино",
    "сигналы",
    "схема",
    "темка",
    "арбитраж",
    "ставка",
    "выигрыш",
    "легкие деньги",
    "раскрутка счета",
)


def _scam_ad_signal(posts: list[dict[str, Any]]) -> tuple[Signal | None, list[str]]:
    """Стоп-слова в рекламных постах: казино/сигналы/схема и т.п. Возвращает (сигнал, найденные слова)."""
    found: list[str] = []
    for post in posts:
        text = post.get("text") or ""
        if not text or not detect_ad(text).is_ad:
            continue
        lowered = _normalize(text)
        for word in SCAM_AD_WORDS:
            normalized_word = _normalize(word)
            if normalized_word in found:
                continue
            if re.search(
                r"(?<![а-яa-z])" + re.escape(normalized_word) + r"(?![а-яa-z])",
                lowered,
            ):
                found.append(normalized_word)
    if not found:
        return None, []
    signal = _signal(
        "scam_ad_words",
        "Стоп-слова выжженной/скам-аудитории в рекламе",
        "Найдено: " + ", ".join(found) + ".",
        25,
        "high",
    )
    return signal, found


def _slice_signals(period: dict[str, Any] | None) -> list[Signal]:
    """Ищет «полку» и резкий обвал охвата между месяцами.

    Накрутку часто делают разово: месяц назад просмотры были в разы выше,
    а потом вернулись к норме. Обратный случай — резкий обвал при том же
    числе постов — тоже повод присмотреться.
    """
    if not period:
        return []
    slices = [item for item in period.get("slices") or [] if item.get("posts", 0) >= 5]
    medians = [item.get("median_views") for item in slices]
    usable = [value for value in medians if value]
    if len(usable) < 2:
        return []

    newest = slices[0].get("median_views")
    previous = slices[1].get("median_views")
    signals: list[Signal] = []

    if newest and previous and previous > 0 and newest / previous >= 3:
        signals.append(
            _signal(
                "reach_spike",
                "Резкий скачок охвата за последний месяц",
                f"Медиана просмотров выросла с {_num(previous)} до {_num(newest)} "
                f"(×{newest / previous:.1f}). Органический рост бывает, но такой "
                "рывок без роста подписчиков часто означает докупку просмотров.",
                10,
                "medium",
            )
        )
    if newest and previous and newest > 0 and previous / newest >= 3:
        signals.append(
            _signal(
                "reach_shelf",
                "Охват резко упал после прошлого месяца",
                f"Медиана просмотров упала с {_num(previous)} до {_num(newest)}. "
                "Похоже на «полку»: раньше просмотры накручивались, а теперь "
                "канал вернулся к естественному уровню.",
                14,
                "medium",
            )
        )

    # Полка на ровном уровне: два старых месяца почти одинаковы,
    # а третий (свежий) заметно ниже при том же количестве постов.
    if len(usable) >= 3 and newest and previous:
        oldest = slices[2].get("median_views")
        if oldest and newest > 0 and previous > 0:
            if abs(previous - oldest) / oldest <= 0.12 and newest / previous <= 0.45:
                signals.append(
                    _signal(
                        "reach_plateau",
                        "Охват держался на одном уровне, затем упал",
                        f"Два месяца подряд медиана была около {_num(previous)}, "
                        f"а в свежем месяце — {_num(newest)}. Ровная «полка» "
                        "с последующим падением — типичный след временной накрутки.",
                        12,
                        "medium",
                    )
                )
    return signals


def _audience_signals(quality: dict[str, Any]) -> list[Signal]:
    signals: list[Signal] = []
    sampled = quality.get("participants_sampled") or 0
    if sampled < 20:
        return signals

    no_photo = quality.get("no_photo_percent") or 0
    no_username = quality.get("no_username_percent") or 0
    deleted = quality.get("deleted_percent") or 0
    bots = quality.get("bots_percent") or 0

    if no_photo >= 70:
        signals.append(
            _signal(
                "no_photo_70",
                "Большинство участников без фото",
                f"{_pct(no_photo)} выборки ({quality.get('no_photo_count')} из {sampled}) "
                "без аватарки. Массовые аккаунты без фото — типичный признак "
                "накрученной или неживой аудитории.",
                18,
                "high",
            )
        )
    elif no_photo >= 50:
        signals.append(
            _signal(
                "no_photo_50",
                "Много участников без фото",
                f"{_pct(no_photo)} выборки без аватарки. Это выше обычного, "
                "хотя часть живых пользователей тоже скрывает фото.",
                9,
                "medium",
            )
        )

    if no_username >= 80:
        signals.append(
            _signal(
                "no_username_80",
                "У большинства нет username",
                f"{_pct(no_username)} участников выборки без @username. "
                "Свежие боты и массовые аккаунты часто создаются без него.",
                10,
                "medium",
            )
        )
    elif no_username >= 60:
        signals.append(
            _signal(
                "no_username_60",
                "Много аккаунтов без username",
                f"{_pct(no_username)} выборки — без @username.",
                5,
                "low",
            )
        )

    if deleted >= 15:
        signals.append(
            _signal(
                "deleted_15",
                "Высокая доля удалённых аккаунтов",
                f"{_pct(deleted)} выборки — удалённые аккаунты. "
                "Живое сообщество редко состоит из них настолько заметно.",
                15,
                "high",
            )
        )
    elif deleted >= 5:
        signals.append(
            _signal(
                "deleted_5",
                "Есть удалённые аккаунты",
                f"{_pct(deleted)} выборки — удалённые аккаунты. "
                "Не критично, но добавляет риск.",
                7,
                "low",
            )
        )

    if bots >= 10:
        signals.append(
            _signal(
                "bots_share",
                "Заметная доля ботов среди участников",
                f"{_pct(bots)} выборки — боты. В обычных чатах ботов обычно меньше.",
                5,
                "low",
            )
        )

    diversity = quality.get("author_diversity_percent")
    if quality.get("messages_sampled", 0) >= 20 and diversity is not None and diversity < 30:
        signals.append(
            _signal(
                "low_author_diversity",
                "Мало уникальных авторов",
                f"Последние {quality['messages_sampled']} сообщений написали всего "
                f"{quality.get('distinct_authors')} авторов ({_pct(diversity, 0)} уникальности). "
                "Похоже на переписку между собой или накрутку активности.",
                8,
                "medium",
            )
        )

    return signals


def _build_risk(
    signals: list[Signal],
    *,
    confidence: str,
    limited: bool = False,
    no_stats: bool = False,
) -> dict[str, Any]:
    score = max(0, min(100, sum(item.points for item in signals)))
    if score <= RISK_LOW_MAX:
        level, label = "low", "Низкий риск"
    elif score <= RISK_MEDIUM_MAX:
        level, label = "medium", "Средний риск"
    else:
        level, label = "high", "Высокий риск"

    if signals:
        top = [item.title.lower() for item in signals[:3]]
        summary = (
            f"Итоговый риск {score}/100. "
            f"Главные признаки: {', '.join(top)}."
        )
    elif no_stats:
        summary = (
            "Недостаточно данных для полноценной оценки: Telegram не отдаёт "
            "просмотры и реакции для этого объекта."
        )
    else:
        summary = "Явных признаков накрутки не обнаружено: метрики выглядят естественно."

    if confidence == "low":
        summary += " Выборка небольшая — оценка ориентировочная."
    if limited:
        summary += " Доступна только публичная информация."

    return {
        "score": score,
        "level": level,
        "label": label,
        "confidence": confidence,
        "signals_count": len(signals),
        "summary": summary,
        "signals": [item.as_dict() for item in signals],
    }


def _confidence_for(kind: str, stats: dict[str, Any] | None, quality: dict[str, Any] | None) -> str:
    if kind in ("supergroup", "group"):
        sampled = (quality or {}).get("participants_sampled") or 0
        messages = (quality or {}).get("messages_sampled") or 0
        if sampled >= 50 and messages >= 20:
            return "high"
        if sampled >= 20 or messages >= 20:
            return "medium"
        return "low"
    posts = (stats or {}).get("posts_with_views") or 0
    if posts >= 20:
        return "high"
    if posts >= 8:
        return "medium"
    return "low"


# ---------------------------------------------------------------------------
# Основной анализатор
# ---------------------------------------------------------------------------


class TelegramAnalyzer:
    def __init__(
        self,
        *,
        api_id: int,
        api_hash: str,
        session_string: str,
        posts_limit: int = 3000,
        participants_limit: int = 300,
        cache_ttl: int = 3600,
        cache_size: int = 100,
        request_timeout: int = 45,
        window_days: int = WINDOW_DAYS,
        concurrency: int = 2,
    ) -> None:
        # Потолок на случай очень частых каналов: 3000 постов ≈ 30 запросов
        # истории; покрывает 90 дней для каналов до ~33 постов/день.
        self.posts_limit = max(5, min(int(posts_limit), 5000))
        self.window_days = max(7, min(int(window_days), 365))
        self.participants_limit = max(10, min(int(participants_limit), 1000))
        self.request_timeout = max(10, min(int(request_timeout), 90))
        self._cache: TTLCache[str, dict[str, Any]] = TTLCache(
            maxsize=max(1, cache_size), ttl=max(30, cache_ttl)
        )
        self._cache_ttl = cache_ttl
        self._locks: dict[str, asyncio.Lock] = {}
        self._semaphore = asyncio.Semaphore(max(1, min(int(concurrency), 6)))
        # shortcut: кулдаун после FloodWait живёт в памяти процесса и сбрасывается при рестарте — при нескольких воркерах выносить в общее хранилище.
        self._cooldown_until = 0.0
        # История охватов для мониторинга живёт в памяти процесса (как и кэш)
        # и сбрасывается при рестарте сервера — осознанное ограничение.
        # shortcut: 500 записей в памяти, при >500 чистить по старейшей — при росте пользователей перейти на внешнее хранилище.
        self._history: dict[str, dict[str, Any]] = {}
        # Username участников чатов из последней проверки — для пересечения аудитории.
        # shortcut: до 200 чатов в памяти, при переполнении полная очистка — при росте пользователей перейти на внешнее хранилище.
        self._participant_usernames: dict[str, set[str]] = {}
        self._started = False

        self.client = TelegramClient(
            BoundedStringSession(session_string, max_entities=64),
            api_id,
            api_hash,
            device_model="SM-S928B",
            system_version="Android 14",
            app_version="10.14.0",
            lang_code="ru",
            # Никаких «тихих» ожиданий: FloodWait обрабатываем сами.
            flood_sleep_threshold=0,
            # Обновления не нужны — не держим обработчик и его кэш в памяти.
            receive_updates=False,
            entity_cache_limit=64,
            connection_retries=2,
            request_retries=2,
            timeout=self.request_timeout,
            auto_reconnect=True,
        )

    # -- lifecycle ---------------------------------------------------------

    async def start(self) -> None:
        # Строка, сохранённая в Render, могла обрезаться при копировании.
        try:
            if self.client.session.auth_key is None:
                raise ValueError("пустой auth_key")
        except (ValueError, TypeError) as exc:
            raise SessionInvalidError(
                "TELETHON_SESSION повреждена (не удалось прочитать auth_key). "
                "Скопируйте строку из generate_session.py целиком, без пробелов и переносов."
            ) from exc

        try:
            await self.client.connect()
        except ValueError as exc:
            raise SessionInvalidError(
                "TELETHON_SESSION не является валидной строкой StringSession. "
                "Сгенерируйте новую через generate_session.py."
            ) from exc
        except Exception as exc:  # noqa: BLE001 - старт не должен ронять сервис
            logger.exception("Не удалось подключиться к Telegram")
            raise ServiceUnavailableError(
                "Не удалось подключиться к Telegram. Проверьте сеть и настройки API_ID/API_HASH."
            ) from exc

        if not await self.client.is_user_authorized():
            raise SessionInvalidError(
                "TELETHON_SESSION не авторизована. Сгенерируйте новую строку "
                "через generate_session.py и обновите переменную на Render."
            )

        me = await self.client.get_me()
        logger.info(
            "Telethon подключён как %s (id=%s), кэш сущностей ограничен",
            getattr(me, "username", None) or getattr(me, "first_name", "account"),
            getattr(me, "id", "?"),
        )
        self._started = True

    async def stop(self) -> None:
        self._started = False
        try:
            await self.client.disconnect()
        except Exception:  # noqa: BLE001
            logger.debug("Ошибка при отключении Telethon", exc_info=True)

    # -- public API --------------------------------------------------------

    async def analyze(self, raw_target: str) -> dict[str, Any]:
        if not self._started:
            raise ServiceUnavailableError(
                "Telethon не подключён. Проверьте переменные окружения сервера."
            )

        target = normalize_target(raw_target)
        key = target["key"]

        # Дедупликация одновременных запросов по одному ключу.
        lock = self._locks.get(key)
        if lock is None:
            if len(self._locks) > 256:
                self._locks.clear()
            lock = self._locks[key] = asyncio.Lock()

        async with lock:
            cached = self._cache.get(key)
            if cached is not None:
                logger.info("Кэш-хит: %s", key)
                return dict(cached, cached=True)

            async with self._semaphore:
                # Глобальный кулдаун после FloodWait — не долбим Telegram повторно.
                if self._cooldown_until and time.monotonic() < self._cooldown_until:
                    wait = max(1, int(self._cooldown_until - time.monotonic()) + 1)
                    raise AnalyzerError(
                        f"Telegram ограничил частоту запросов. Повторите через {_wait_human(wait)}.",
                        code="flood_wait",
                        http_status=429,
                        retry_after=wait,
                    )
                try:
                    result = await asyncio.wait_for(
                        self._analyze(target), timeout=self.request_timeout
                    )
                except asyncio.TimeoutError as exc:
                    raise AnalyzerError(
                        "Telegram слишком долго отвечает. Попробуйте ещё раз через минуту.",
                        code="timeout",
                        http_status=504,
                        retry_after=30,
                    ) from exc

                reach = self._reach_of(result)
                if reach:
                    prev = self._history.get(key)
                    if prev and prev.get("reach"):
                        change = round((reach - prev["reach"]) / prev["reach"] * 100, 1)
                        result["monitoring"] = {
                            "prev_reach": prev["reach"],
                            "prev_analyzed_at": prev.get("at"),
                            "change_percent": change,
                        }
                    self._history[key] = {"reach": reach, "at": _iso_now()}
                    if len(self._history) > 500:
                        # shortcut: 500 записей в памяти, при >500 чистить по старейшей — при росте пользователей перейти на внешнее хранилище.
                        oldest = min(
                            self._history,
                            key=lambda item: self._history[item].get("at") or "",
                        )
                        del self._history[oldest]

            self._cache[key] = result
            logger.info(
                "Проанализировано %s: тип=%s, риск=%s, сигналов=%s",
                key,
                result["entity"]["type"],
                result["risk"]["score"] if result.get("risk") else "—",
                len(result["risk"]["signals"]) if result.get("risk") else 0,
            )
            return dict(result, cached=False)

    async def watch_target(self, target_value: str) -> dict[str, Any]:
        """Резолвит канал и берёт последний пост с просмотрами для слежки."""
        async with self._semaphore:
            if time.monotonic() < self._cooldown_until:
                raise AnalyzerError(
                    "Telegram ограничил частоту запросов. Повторите позже.",
                    code="flood_wait",
                    http_status=429,
                    retry_after=int(self._cooldown_until - time.monotonic()) + 1,
                )
            try:
                entity = await self.client.get_entity("@" + target_value)
                if not getattr(entity, "broadcast", False):
                    raise AnalyzerError(
                        "Слежка доступна только для каналов.",
                        code="invalid_target",
                        http_status=400,
                    )
                async for msg in self.client.iter_messages(entity, limit=20):
                    if msg and getattr(msg, "views", None):
                        return {
                            "channel_id": entity.id,
                            "access_hash": entity.access_hash,
                            "post_id": msg.id,
                            "title": getattr(entity, "title", "") or "",
                            "username": getattr(entity, "username", None),
                            "views": int(msg.views),
                        }
            except errors.FloodWaitError as exc:
                self._cooldown_until = time.monotonic() + int(exc.seconds)
                raise AnalyzerError(
                    f"Telegram ограничил частоту запросов. Повторите через "
                    f"{_wait_human(exc.seconds)}.",
                    code="flood_wait",
                    http_status=429,
                    retry_after=int(exc.seconds),
                ) from exc
            raise AnalyzerError(
                "Нет постов с просмотрами для слежки.",
                code="no_posts",
                http_status=400,
            )

    def participant_usernames(self, key: str) -> set[str] | None:
        """Сет username участников чата, собранный при последней проверке (или None)."""
        return self._participant_usernames.get(key)

    def in_cooldown(self) -> bool:
        """True, если аккаунт временно в кулдауне после FloodWait."""
        return bool(self._cooldown_until and time.monotonic() < self._cooldown_until)

    def _reach_of(self, result: dict[str, Any]) -> int | None:
        ad = result.get("ad") or {}
        period = result.get("period") or {}
        return ad.get("reach_estimate") or period.get("mature_median_views") or None

    def cache_info(self) -> dict[str, int]:
        return {
            "size": len(self._cache),
            "maxsize": self._cache.maxsize,
            "ttl_seconds": self._cache_ttl,
        }

    # -- internal ----------------------------------------------------------

    async def _analyze(self, target: dict[str, str]) -> dict[str, Any]:
        started_at = time.monotonic()
        try:
            entity, preview = await self._resolve(target)

            if preview is not None:
                result = self._build_preview(target, preview)
            elif isinstance(entity, Channel):
                result = await self._analyze_channel(target, entity)
            elif isinstance(entity, Chat):
                result = await self._analyze_group(target, entity, is_basic_group=True)
            elif isinstance(entity, User):
                if entity.bot:
                    raise InvalidTargetError("Боты не поддерживаются. Проверьте канал или чат.")
                result = await self._analyze_user(target, entity)
            else:
                raise TargetNotFoundError(
                    "Не удалось определить тип ресурса. Поддерживаются каналы и чаты."
                )

            result["analysis_ms"] = round((time.monotonic() - started_at) * 1000)
            return result

        except errors.FloodWaitError as exc:
            logger.warning("FloodWait: %s сек для %s", exc.seconds, target["key"])
            self._cooldown_until = time.monotonic() + int(exc.seconds)
            raise AnalyzerError(
                f"Telegram ограничил частоту запросов. Повторите через "
                f"{_wait_human(exc.seconds)}.",
                code="flood_wait",
                http_status=429,
                retry_after=int(exc.seconds),
            ) from exc
        except (
            errors.AuthKeyUnregisteredError,
            errors.SessionRevokedError,
            errors.UserDeactivatedBanError,
            errors.UserDeactivatedError,
            errors.PhoneNumberBannedError,
        ) as exc:
            raise SessionInvalidError(
                "Сессия TELETHON_SESSION недействительна или аккаунт заблокирован. "
                "Сгенерируйте новую сессию."
            ) from exc
        except (errors.UsernameInvalidError, errors.UsernameNotOccupiedError) as exc:
            raise TargetNotFoundError(
                "Такого username нет в Telegram. Проверьте ссылку."
            ) from exc
        except errors.InviteHashExpiredError as exc:
            raise TargetNotFoundError(
                "Срок действия invite-ссылки истёк. Попросите новую ссылку."
            ) from exc
        except errors.InviteHashInvalidError as exc:
            raise TargetNotFoundError("Invite-ссылка недействительна.") from exc
        except (errors.ChannelPrivateError, errors.ChatAdminRequiredError) as exc:
            raise PrivateTargetError(
                "Ресурс приватный: аккаунт из TELETHON_SESSION не имеет доступа. "
                "Добавьте его в канал/чат или используйте публичный @username."
            ) from exc
        except errors.RPCError as exc:
            logger.warning("Telegram RPC error для %s: %s", target["key"], exc, exc_info=True)
            raise AnalyzerError(
                f"Telegram API вернул ошибку: {exc.__class__.__name__}. Попробуйте позже.",
                code="telegram_api_error",
                http_status=502,
            ) from exc
        except ValueError as exc:
            raise TargetNotFoundError(
                "Не удалось найти ресурс. Проверьте username или ссылку."
            ) from exc

    async def _resolve(
        self, target: dict[str, str]
    ) -> tuple[Any | None, ChatInvite | None]:
        if target["kind"] == "invite":
            invite = await self.client(CheckChatInviteRequest(target["value"]))
            if isinstance(invite, (ChatInviteAlready, ChatInvitePeek)):
                chat = invite.chat
                if isinstance(chat, (ChannelForbidden, ChatForbidden)):
                    raise PrivateTargetError(
                        "Telegram ограничивает доступ к этому ресурсу для аккаунта из TELETHON_SESSION."
                    )
                return chat, None
            if isinstance(invite, ChatInvite):
                return None, invite
            raise TargetNotFoundError("Не удалось распознать приглашение Telegram.")

        entity = await self.client.get_entity("@" + target["value"])
        if isinstance(entity, (ChannelForbidden, ChatForbidden)):
            raise PrivateTargetError(
                "Telegram ограничивает доступ к ресурсу для аккаунта из TELETHON_SESSION."
            )
        return entity, None

    # -- channels & groups -------------------------------------------------

    async def _analyze_channel(self, target: dict[str, str], entity: Channel) -> dict[str, Any]:
        kind = "channel" if entity.broadcast else "supergroup"

        try:
            full = await self.client(GetFullChannelRequest(channel=entity))
        except errors.ChatAdminRequiredError:
            full = None
        except errors.RPCError:
            full = None
            logger.info("GetFullChannel недоступен для %s", target["key"])

        about = (getattr(full, "about", None) or "").strip()
        subscribers = (
            getattr(full, "participants_count", None)
            or getattr(entity, "participants_count", None)
            or None
        )
        comments_enabled = bool(getattr(full, "linked_chat_id", None)) if kind == "channel" else None
        entity_payload = self._entity_payload(
            kind=kind,
            entity=entity,
            about=about,
            subscribers=subscribers,
            comments_enabled=comments_enabled,
        )

        notes: list[str] = []
        if not entity.username:
            notes.append(
                "У ресурса нет публичного @username. Ссылку на него можно получить только по приглашению."
            )
        notes.append(
            f"Анализируются посты за {self.window_days} дней (до {self.posts_limit} публикаций)."
        )

        posts, post_note, reached_limit = await self._collect_posts_windowed(target, entity)
        if post_note:
            notes.append(post_note)

        stats = self._build_stats(posts, subscribers, kind)
        period = self._build_period(posts, self._effective_window(posts), reached_limit)
        if period["requested_days"] > WINDOW_DAYS:
            notes.append(
                f"За {WINDOW_DAYS} дней постов мало — окно расширено до "
                f"{period['requested_days']} дней, чтобы выборка была представительной."
            )
        if period["truncated_by_limit"]:
            notes.append(
                f"В окне больше {self.posts_limit} публикаций — анализ ограничен "
                "последними постами, чтобы не упереться в лимиты Telegram."
            )
        if posts and not stats.get("posts_with_views"):
            notes.append(
                "Просмотры постов недоступны. Для приватных каналов Telegram скрывает метрики."
            )
        if not posts:
            notes.append("В истории нет доступных постов — просмотры и реакции не собраны.")

        reactions_enabled: bool | None = None
        available_reactions = getattr(full, "available_reactions", None)
        if available_reactions is not None:
            reactions_enabled = not isinstance(available_reactions, ChatReactionsNone)
            if reactions_enabled is False:
                notes.append("Реакции в канале отключены — их отсутствие не считается нарушением.")

        theme = self._build_theme(entity_payload, posts)
        signals = _flag_signals(entity_payload)
        signals += _post_signals(
            kind,
            stats,
            subscribers=subscribers,
            reactions_enabled=reactions_enabled,
            comments_enabled=comments_enabled,
            is_chat=kind == "supergroup",
            theme_code=theme.get("code"),
        )
        if kind == "channel":
            signals += _slice_signals(period)
            packet = _copy_paste_reaction_signal(posts)
            if packet:
                signals.append(packet)
            step = _reach_step_signal(posts)
            if step:
                signals.append(step)
            shift = _theme_shift_signal(posts, theme.get("code"))
            if shift:
                signals.append(shift)
            scam_sig, scam_words = _scam_ad_signal(posts)
            if scam_sig:
                signals.append(scam_sig)
                notes.append("Красный флаг: в рекламе найдены стоп-слова — " + ", ".join(scam_words) + ".")

        quality = None
        if kind == "supergroup":
            quality = await self._collect_chat_quality(target, entity, posts)
            lang_top = quality.get("lang_top")
            lang_dist = quality.get("lang_distribution")
            language: dict[str, Any] = {
                "source": "participants",
                "top": lang_top,
                "top_share": lang_dist.get(lang_top) if lang_top and lang_dist else None,
                "detail": lang_dist,
                "sampled": quality.get("participants_sampled"),
            }
            if quality.get("available"):
                signals += _audience_signals(quality)
            elif quality.get("reason"):
                notes.append(quality["reason"])
        else:
            samples = [entity_payload.get("title") or "", entity_payload.get("description") or ""] + [
                p.get("text") or "" for p in posts
            ]
            dist = _language_distribution(samples)
            language = {
                "source": "text",
                "top": None,
                "top_share": None,
                "detail": dist,
                "sampled": None,
            }
            if dist:
                top = max(dist, key=dist.get)
                language["top"] = top
                language["top_share"] = dist[top]
        ad = self._build_ad(theme=theme, period=period, subscribers=subscribers) if kind == "channel" else None
        # Рекламная загрузка и охват именно рекламных постов: закупщику
        # важнее «сколько даст реклама», чем медиана по всему каналу.
        ad_load = analyze_ad_load(posts) if kind == "channel" else None
        if ad is not None and ad_load is not None:
            ad = merge_into_ad(ad, ad_load)
        period["trend"] = build_trend(period.get("slices") or [])
        if theme.get("label") is None and posts:
            notes.append(
                "Тематику определить не удалось: посты не дали явных совпадений. "
                "Цена рекламы посчитана по средней нише."
            )

        confidence = _confidence_for(kind, stats, quality)
        risk = _build_risk(signals, confidence=confidence, no_stats=not stats.get("posts_with_views"))

        return {
            "input": target["display"],
            "cached": False,
            "analyzed_at": _iso_now(),
            "cache_ttl_seconds": self._cache_ttl,
            "entity": entity_payload,
            "capabilities": _capabilities(kind),
            "stats": stats,
            "period": period,
            "theme": theme,
            "language": language,
            "ad": ad,
            "risk": risk,
            "chat_quality": quality,
            "notes": notes,
            "warnings": self._entity_warnings(entity_payload),
        }

    async def _analyze_group(
        self, target: dict[str, str], entity: Chat, *, is_basic_group: bool
    ) -> dict[str, Any]:
        about = ""
        full = None
        try:
            full = await self.client(GetFullChatRequest(entity.id))
            about = (getattr(full, "about", None) or "").strip()
        except errors.RPCError:
            logger.info("GetFullChat недоступен для %s", target["key"])

        participants = getattr(entity, "participants_count", None) or None
        entity_payload = self._entity_payload(
            kind="group", entity=entity, about=about, subscribers=participants
        )

        notes = [
            "Для групповых чатов ER не рассчитывается: просмотры сообщений "
            "не отражают охват так, как в каналах.",
            f"Выборка участников — до {self.participants_limit} человек.",
        ]
        if is_basic_group:
            notes.append("Это классическая группа (не супергруппа): список участников и история ограничены.")

        posts, post_note, reached_limit = await self._collect_posts_windowed(target, entity)
        if post_note:
            notes.append(post_note)
        stats = self._build_stats(posts, participants, "group")
        period = self._build_period(posts, self._effective_window(posts), reached_limit)
        theme = self._build_theme(entity_payload, posts)

        quality = await self._collect_chat_quality(target, entity, posts)
        if not quality.get("available") and quality.get("reason"):
            notes.append(quality["reason"])
        lang_top = quality.get("lang_top")
        lang_dist = quality.get("lang_distribution")
        language = {
            "source": "participants",
            "top": lang_top,
            "top_share": lang_dist.get(lang_top) if lang_top and lang_dist else None,
            "detail": lang_dist,
            "sampled": quality.get("participants_sampled"),
        }

        signals = _flag_signals(entity_payload)
        signals += _audience_signals(quality)
        signals += _post_signals(
            "group",
            stats,
            subscribers=participants,
            reactions_enabled=None,
            comments_enabled=False,
            is_chat=True,
            theme_code=theme.get("code"),
        )

        confidence = _confidence_for("group", stats, quality)
        risk = _build_risk(signals, confidence=confidence, no_stats=not stats.get("posts_with_views"))

        return {
            "input": target["display"],
            "cached": False,
            "analyzed_at": _iso_now(),
            "cache_ttl_seconds": self._cache_ttl,
            "entity": entity_payload,
            "capabilities": _capabilities("group"),
            "stats": stats,
            "period": period,
            "theme": theme,
            "language": language,
            "ad": None,
            "risk": risk,
            "chat_quality": quality,
            "notes": notes,
            "warnings": self._entity_warnings(entity_payload),
        }

    # -- users -------------------------------------------------------------

    async def _analyze_user(self, target: dict[str, str], entity: User) -> dict[str, Any]:
        about = ""
        try:
            full = await self.client(GetFullUserRequest(entity))
            about = (getattr(full, "about", None) or "").strip()
        except errors.RPCError:
            pass
        entity_payload = self._entity_payload(
            kind="user", entity=entity, about=about, subscribers=None
        )
        return {
            "input": target["display"],
            "cached": False,
            "analyzed_at": _iso_now(),
            "cache_ttl_seconds": self._cache_ttl,
            "entity": entity_payload,
            "capabilities": _capabilities("user"),
            "stats": None,
            "period": None,
            "theme": None,
            "ad": None,
            "risk": None,
            "chat_quality": None,
            "notes": [
                "Это обычный пользователь, а не канал/чат. Скоринг накрутки "
                "для личных аккаунтов не рассчитывается.",
                "Показаны только публичные поля профиля.",
            ],
            "warnings": [],
        }

    def _build_preview(self, target: dict[str, str], invite: ChatInvite) -> dict[str, Any]:
        kind = "channel" if invite.broadcast else ("supergroup" if invite.megagroup else "group")
        entity_payload = {
            "type": kind,
            "type_label": TYPE_LABELS[kind],
            "title": invite.title or "Приватный ресурс",
            "username": None,
            "link": None,
            "description": (invite.about or "").strip(),
            "subscribers": invite.participants_count if kind == "channel" else None,
            "participants": invite.participants_count if kind != "channel" else None,
            "created_at": None,
            "verified": bool(getattr(invite, "verified", False)),
            "scam": bool(getattr(invite, "scam", False)),
            "fake": bool(getattr(invite, "fake", False)),
            "restricted": False,
            "is_private": True,
            "is_member": False,
            "has_photo": False,
        }
        signals = _flag_signals(entity_payload)
        risk = _build_risk(signals, confidence="low", limited=True)
        notes = [
            "Аккаунт из TELETHON_SESSION не состоит в этом ресурсе, поэтому доступна "
            "только публичная информация приглашения: название, описание и число участников.",
            "Чтобы увидеть посты и полную статистику, войдите аккаунтом в канал/чат "
            "и повторите проверку.",
        ]
        if getattr(invite, "request_needed", False):
            notes.append("Вступление по заявке: администратор должен одобрить запрос.")
        return {
            "input": target["display"],
            "cached": False,
            "analyzed_at": _iso_now(),
            "cache_ttl_seconds": self._cache_ttl,
            "entity": entity_payload,
            "stats": None,
            "risk": risk,
            "chat_quality": None,
            "notes": notes,
            "warnings": ["Приватный ресурс: статистика постов и аудитории недоступна."],
        }

    # -- data collection ---------------------------------------------------

    def _entity_payload(
        self,
        *,
        kind: str,
        entity: Any,
        about: str,
        subscribers: int | None,
        comments_enabled: bool | None = None,
    ) -> dict[str, Any]:
        username = getattr(entity, "username", None) or None
        created = _safe_date(getattr(entity, "date", None))
        photo = getattr(entity, "photo", None)
        has_photo = photo is not None and type(photo).__name__ not in {
            "UserProfilePhotoEmpty",
            "ChatPhotoEmpty",
        }
        is_member = not bool(getattr(entity, "left", False))

        return {
            "type": kind,
            "type_label": TYPE_LABELS.get(kind, kind),
            "title": (getattr(entity, "title", None) or getattr(entity, "first_name", None) or "Без названия").strip(),
            "username": username,
            "link": f"https://t.me/{username}" if username else None,
            "contact": _extract_contact(about, username),
            "description": (about or "")[:1200],
            "subscribers": subscribers if kind == "channel" else None,
            "participants": subscribers if kind != "channel" else None,
            "created_at": _date_str(created),
            "age_days": (datetime.now(timezone.utc) - created).days if created else None,
            "comments_status": (
                "Открыты" if comments_enabled is True else ("Закрыты" if comments_enabled is False else None)
            ) if kind == "channel" else None,
            "verified": bool(getattr(entity, "verified", False)),
            "scam": bool(getattr(entity, "scam", False)),
            "fake": bool(getattr(entity, "fake", False)),
            "restricted": bool(getattr(entity, "restricted", False)),
            "is_private": username is None,
            "is_member": is_member,
            "has_photo": has_photo,
        }

    async def _collect_posts(
        self,
        target: dict[str, str],
        entity: Any,
        window_days: int | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Собирает посты за окно по дате (по умолчанию 90 дней).

        Останавливаемся, когда дошли до поста старше окна или упёрлись в
        posts_limit (защита от FloodWait на сверхчастых каналах).
        """
        days = max(7, min(int(window_days or self.window_days), 365))
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        posts: list[dict[str, Any]] = []
        reached_limit = False
        try:
            async for message in self.client.iter_messages(entity, limit=self.posts_limit):
                if isinstance(message, (MessageEmpty, MessageService)):
                    continue
                reactions = 0
                reaction_emojis: dict[str, int] = {}
                raw_reactions = getattr(message, "reactions", None)
                if raw_reactions is not None:
                    for item in getattr(raw_reactions, "results", None) or []:
                        count = int(getattr(item, "count", 0) or 0)
                        reactions += count
                        reaction = getattr(item, "reaction", None)
                        emoticon = getattr(reaction, "emoticon", None)
                        if emoticon and count > 0:
                            reaction_emojis[emoticon] = reaction_emojis.get(emoticon, 0) + count

                replies = getattr(message, "replies", None)
                comments = int(getattr(replies, "replies", 0) or 0) if replies else 0

                author = getattr(message, "from_id", None)
                message_date = _safe_date(getattr(message, "date", None))
                # Сообщения приходят от новых к старым: первый пост старше
                # окна означает, что дальше смотреть нечего.
                if message_date is not None and message_date < cutoff:
                    break
                # Первые 400 символов хватает для тематики; медиа не скачиваем.
                raw_text = getattr(message, "raw_text", None) or getattr(message, "message", None) or ""
                posts.append(
                    {
                        "views": getattr(message, "views", None),
                        "reactions": reactions,
                        "reaction_emojis": reaction_emojis,
                        "forwards": int(getattr(message, "forwards", 0) or 0),
                        "comments": comments,
                        "date": message_date,
                        "author": str(author) if author is not None else None,
                        "text": str(raw_text)[:400],
                    }
                )
            else:
                # Цикл закончился сам — значит, упёрлись в posts_limit.
                reached_limit = True
        except errors.FloodWaitError:
            raise
        except (errors.ChannelPrivateError, errors.ChatAdminRequiredError) as exc:
            logger.info("Нет доступа к истории %s: %s", target["key"], exc)
            return [], "Нет доступа к истории сообщений — статистика по постам недоступна."
        except errors.RPCError as exc:
            logger.warning("Ошибка чтения истории %s: %s", target["key"], exc)
            return posts, "Не удалось прочитать часть истории сообщений."

        return posts, None

    async def _collect_posts_windowed(
        self, target: dict[str, str], entity: Any
    ) -> tuple[list[dict[str, Any]], str | None, bool]:
        """Собирает посты за окно, расширяя его до 180 дней при малой выборке.

        Возвращает (посты, предупреждение, упёрлись_ли_в_лимит).
        Второй проход по истории стоит дорого, поэтому делаем его только
        когда постов действительно мало.
        """
        posts, note = await self._collect_posts(target, entity, self.window_days)
        reached_limit = len(posts) >= self.posts_limit
        if len(posts) >= MIN_POSTS_FOR_WINDOW or reached_limit:
            return posts, note, reached_limit

        wider, wider_note = await self._collect_posts(target, entity, FALLBACK_WINDOW_DAYS)
        if len(wider) > len(posts):
            return wider, wider_note or note, len(wider) >= self.posts_limit
        return posts, note, reached_limit

    def _effective_window(self, posts: list[dict[str, Any]]) -> int:
        """Сколько дней реально покрывает выборка (для честной подписи в UI)."""
        dates = [item["date"] for item in posts if item.get("date") is not None]
        if not dates:
            return self.window_days
        newest = max(dates)
        oldest = min(dates)
        span = (newest - oldest).total_seconds() / 86400
        # Окно — от самого старого поста до «сейчас», но не меньше запрошенного
        # минимума и не больше максимального.
        now = datetime.now(timezone.utc)
        covered = (now - oldest).total_seconds() / 86400
        if covered <= self.window_days:
            return self.window_days
        if span <= FALLBACK_WINDOW_DAYS and covered >= FALLBACK_WINDOW_DAYS:
            return FALLBACK_WINDOW_DAYS
        return min(FALLBACK_WINDOW_DAYS, max(self.window_days, round(covered)))

    # -- окно, срезы, зрелые посты -----------------------------------------

    def _slice_by_days(
        self, posts: list[dict[str, Any]], slice_days: int
    ) -> list[list[dict[str, Any]]]:
        """Делит посты на последовательные срезы по N дней (новые первыми).

        Индекс 0 — последние N дней, индекс 1 — от N до 2N дней назад и т.д.
        Пустые срезы сохраняются: фронтенду важно видеть «в этом месяце
        вообще ничего не публиковали».
        """
        now = datetime.now(timezone.utc)
        slices: list[list[dict[str, Any]]] = []
        for index in range(SLICE_COUNT):
            end = now - timedelta(days=index * slice_days)
            start = end - timedelta(days=slice_days)
            bucket = [
                post
                for post in posts
                if post.get("date") is not None and start <= post["date"] < end
            ]
            slices.append(bucket)
        return slices

    @staticmethod
    def _slice_stats(posts: list[dict[str, Any]]) -> dict[str, Any]:
        views = [item["views"] for item in posts if item.get("views") is not None]
        reactions = [item["reactions"] for item in posts]
        return {
            "posts": len(posts),
            "posts_with_views": len(views),
            "median_views": round(statistics.median(views)) if views else None,
            "avg_views": round(statistics.fmean(views)) if views else None,
            "avg_reactions": round(statistics.fmean(reactions), 1) if reactions else None,
        }

    def _build_slices(self, posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        result: list[dict[str, Any]] = []
        for index, bucket in enumerate(self._slice_by_days(posts, SLICE_DAYS)):
            stats = self._slice_stats(bucket)
            end = now - timedelta(days=index * SLICE_DAYS)
            start = end - timedelta(days=SLICE_DAYS)
            result.append(
                {
                    "index": index,
                    "from": _date_str(start),
                    "to": _date_str(end),
                    "period_days": SLICE_DAYS,
                    **stats,
                }
            )
        return result

    @staticmethod
    def _mature_posts(posts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Посты старше MATURE_AFTER_DAYS дней: их просмотры уже набраны."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=MATURE_AFTER_DAYS)
        return [
            post
            for post in posts
            if post.get("views") is not None
            and post.get("date") is not None
            and post["date"] <= cutoff
        ]

    def _build_period(
        self,
        posts: list[dict[str, Any]],
        requested_days: int,
        reached_limit: bool,
    ) -> dict[str, Any]:
        """Сводка «за период»: сколько постов, срезы, зрелая медиана, тренд."""
        dates = [item["date"] for item in posts if item.get("date") is not None]
        now = datetime.now(timezone.utc)
        actual_days = requested_days
        if dates:
            oldest = min(dates)
            actual_days = max(1, min(requested_days, round((now - oldest).total_seconds() / 86400)))
        mature = self._mature_posts(posts)
        mature_views = [post["views"] for post in mature]
        slices = self._build_slices(posts)
        return {
            "requested_days": requested_days,
            "actual_days": actual_days,
            "mature_after_days": MATURE_AFTER_DAYS,
            "mature_posts": len(mature),
            "mature_median_views": round(statistics.median(mature_views)) if mature_views else None,
            "mature_avg_views": round(statistics.fmean(mature_views)) if mature_views else None,
            "slices": slices,
            "truncated_by_limit": reached_limit,
        }

    def _build_theme(
        self,
        entity_payload: dict[str, Any],
        posts: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Определяет тематику канала и рыночный CPM по ней."""

        texts = [post.get("text") or "" for post in posts if post.get("text")]
        result = classify_theme(
            title=entity_payload.get("title") or "",
            description=entity_payload.get("description") or "",
            texts=texts,
        )
        return result.as_dict()

    @staticmethod
    def _auto_ctr(demand: str | None) -> dict[str, Any]:
        return auto_ctr(demand)

    def _build_ad(
        self,
        *,
        theme: dict[str, Any],
        period: dict[str, Any] | None,
        subscribers: int | None,
    ) -> dict[str, Any] | None:
        """Ожидаемый охват и ориентировочная цена поста.

        Считаем от медианы зрелых просмотров: у свежих постов охват ещё
        не набран, и оценка цены занизилась бы. Цена поста — это подписчики ×
        CPM ниши / 1000 (как у биржи TeleTarget); медиана CPM берётся из
        тематики. Охват остаётся отдельным полем reach_estimate — по нему
        считаются клики и CPC.
        """

        if not period:
            return None
        reach = period.get("mature_median_views") or period.get("mature_avg_views")
        cpm = (theme or {}).get("cpm") or {}
        if not reach or not subscribers or not cpm.get("mid"):
            return None

        mid = cpm["mid"]
        low = cpm["low"]
        high = cpm["high"]

        def _round_money(value: float) -> int:
            if value >= 10000:
                return int(round(value / 500.0) * 500)
            if value >= 2000:
                return int(round(value / 100.0) * 100)
            return int(round(value / 10.0) * 10)

        cpm_actual = None
        if subscribers:
            cpm_actual = round(reach / subscribers * 100, 1)

        # CTR не спрашиваем у пользователя: считаем от спроса на нишу.
        ctr = auto_ctr((theme or {}).get("demand"))
        clicks = int(round(reach * ctr["percent"] / 100))
        ctr["clicks"] = clicks
        ctr["cpc"] = round(subscribers * mid / 1000 / clicks, 1) if clicks else None
        # Цена перехода против ориентира по нише: закупщик сравнивает
        # именно её, а не только CPM.
        cpc_market = cpc_benchmark((theme or {}).get("code"), ctr["cpc"])

        return {
            "reach_estimate": int(reach),
            "price": {
                "low": _round_money(subscribers * low / 1000),
                "mid": _round_money(subscribers * mid / 1000),
                "high": _round_money(subscribers * high / 1000),
                "currency": "RUB",
            },
            "cpm": {"low": low, "mid": mid, "high": high, "unit": "RUB/1000 подписчиков"},
            "reach_per_1000_subscribers": cpm_actual,
            "price_per_1000_subscribers": mid,
            "ctr": ctr,
            "cpc_market": cpc_market,
            "disclaimer": (
                "Ориентир для торга, а не приговор: цена зависит от формата, "
                "нативности, эксклюзивности и сезона. Просмотры ≠ уникальные люди. "
                "CTR рассчитан по спросу в нише — это эвристика, а не гарантия."
            ),
        }

    def _build_stats(
        self, posts: list[dict[str, Any]], subscribers: int | None, kind: str
    ) -> dict[str, Any]:
        views = [item["views"] for item in posts if item.get("views") is not None]
        reactions = [item["reactions"] for item in posts]
        forwards = [item["forwards"] for item in posts]
        comments = [item["comments"] for item in posts]
        dates = [item["date"] for item in posts if item.get("date") is not None]

        stats: dict[str, Any] = {
            "posts_analyzed": len(posts),
            "posts_with_views": len(views),
            "period_days": None,
            "posts_per_day": None,
            "avg_views": None,
            "median_views": None,
            "stdev_views": None,
            "cv_percent": None,
            "cv_mature_percent": None,
            "min_views": None,
            "max_views": None,
            "avg_reactions": None,
            "avg_forwards": None,
            "avg_comments": None,
            "reactions_per_repost": None,
            "fastest_hour_share": None,
            "new_vs_old_reach_ratio": None,
            "er_percent": None,
            "engagement_percent": None,
            "first_post_at": _date_str(min(dates)) if dates else None,
            "last_post_at": _date_str(max(dates)) if dates else None,
            "views_series": [],
            "outlier_posts": 0,
            "max_to_median": None,
        }
        if not posts:
            return stats

        stats["avg_reactions"] = round(statistics.fmean(reactions), 1) if reactions else 0.0
        stats["avg_forwards"] = round(statistics.fmean(forwards), 1) if forwards else 0.0
        stats["avg_comments"] = round(statistics.fmean(comments), 1) if comments else 0.0

        if dates:
            span_seconds = (max(dates) - min(dates)).total_seconds()
            period_days = span_seconds / 86400
            if period_days > 0:
                stats["period_days"] = round(max(period_days, 0.1), 1)
                stats["posts_per_day"] = round(len(posts) / max(period_days, 0.1), 2)

        if not views:
            return stats

        mean_views = statistics.fmean(views)
        median_views = statistics.median(views)
        stdev = statistics.pstdev(views) if len(views) > 1 else 0.0

        stats.update(
            {
                "avg_views": round(mean_views),
                "median_views": round(median_views),
                "stdev_views": round(stdev),
                "min_views": min(views),
                "max_views": max(views),
                "views_series": list(views[::-1]),  # от старых к новым
            }
        )
        if mean_views > 0:
            stats["cv_percent"] = round(stdev / mean_views * 100, 1)
            stats["engagement_percent"] = round(
                (stats["avg_reactions"] + stats["avg_forwards"] + stats["avg_comments"])
                / mean_views
                * 100,
                2,
            )
            if kind == "channel" and subscribers:
                stats["er_percent"] = round(mean_views / subscribers * 100, 2)
                # Эвристика «мёртвых» подписчиков: живой канал обычно имеет ER 25–40%.
                # Если ER ниже, часть подписчиков не видит посты — оцениваем их долю.
                reference_er = 30.0
                inactive = max(0.0, min(100.0, (1.0 - stats["er_percent"] / reference_er) * 100.0))
                stats["inactive_subscribers_percent"] = round(inactive, 1)

        if median_views > 0:
            stats["max_to_median"] = round(max(views) / median_views, 2)

        if len(views) >= 8 and stdev > 0:
            stats["outlier_posts"] = sum(
                1 for value in views if abs(value - mean_views) / stdev >= 2.5
            )

        # Сегментные метрики считаем только для каналов: в чатах просмотры
        # означают другое, и сравнивать их с охватом подписчиков нельзя.
        if kind == "channel":
            now = datetime.now(timezone.utc)
            dated_views = [
                (_safe_date(item.get("date")), item["views"])
                for item in posts
                if item.get("views") is not None and item.get("date") is not None
            ]
            dated_views = [(post_date, value) for post_date, value in dated_views if post_date]

            mature = [
                (post_date, value)
                for post_date, value in dated_views
                if post_date <= now - timedelta(days=MATURE_AFTER_DAYS)
            ]
            recent_mature = sorted(mature, key=lambda pair: pair[0], reverse=True)[:15]
            if len(recent_mature) >= 5:
                sample = [value for _, value in recent_mature]
                sample_mean = statistics.fmean(sample)
                if sample_mean > 0:
                    stats["cv_mature_percent"] = round(
                        statistics.pstdev(sample) / sample_mean * 100, 1
                    )

            avg_forwards = stats.get("avg_forwards")
            if stats.get("avg_reactions") is not None and avg_forwards and avg_forwards > 0:
                stats["reactions_per_repost"] = round(
                    stats["avg_reactions"] / avg_forwards, 2
                )

            mature_median = (
                statistics.median([value for _, value in mature]) if mature else None
            )
            hour_cutoff = now - timedelta(minutes=60)
            fresh_views = [
                value for post_date, value in dated_views if post_date > hour_cutoff
            ]
            if fresh_views and mature_median and mature_median > 0:
                stats["fastest_hour_share"] = round(
                    max(fresh_views) / mature_median * 100, 1
                )

            old_cutoff = now - timedelta(days=14)
            old_views = [
                value for post_date, value in dated_views if post_date < old_cutoff
            ]
            if recent_mature and old_views:
                new_median = statistics.median([value for _, value in recent_mature[:10]])
                old_median = statistics.median(old_views)
                if old_median > 0:
                    stats["new_vs_old_reach_ratio"] = round(
                        new_median / old_median * 100, 1
                    )

        return stats

    async def _collect_chat_quality(
        self, target: dict[str, str], entity: Any, posts: list[dict[str, Any]]
    ) -> dict[str, Any]:
        quality: dict[str, Any] = {
            "available": False,
            "reason": None,
            "participants_sampled": 0,
            "no_photo_count": 0,
            "no_photo_percent": None,
            "no_username_count": 0,
            "no_username_percent": None,
            "deleted_count": 0,
            "deleted_percent": None,
            "bots_count": 0,
            "bots_percent": None,
            "lang_top": None,
            "lang_distribution": None,
            "messages_sampled": len(posts),
            "distinct_authors": 0,
            "author_diversity_percent": None,
            "sampling_note": None,
        }

        authors = [item["author"] for item in posts if item.get("author")]
        if authors:
            quality["distinct_authors"] = len(set(authors))
            quality["author_diversity_percent"] = round(
                len(set(authors)) / len(authors) * 100, 1
            )

        try:
            users = await self.client.get_participants(
                entity, limit=self.participants_limit
            )
        except errors.ChatAdminRequiredError:
            quality["reason"] = (
                "Список участников скрыт администраторами: проверить качество "
                "аудитории невозможно."
            )
            return quality
        except errors.FloodWaitError:
            raise
        except errors.RPCError as exc:
            logger.info("Не удалось получить участников %s: %s", target["key"], exc)
            quality["reason"] = "Не удалось получить выборку участников чата."
            return quality
        except (ValueError, TypeError):
            quality["reason"] = "Список участников недоступен для этого типа чата."
            return quality

        sampled = len(users)
        if sampled == 0:
            quality["reason"] = "Telegram вернул пустой список участников."
            return quality
        total = getattr(entity, "participants_count", None)
        sampling_note = None
        if total is not None and sampled < total:
            sampling_note = (
                f"Telegram отдал {sampled} из {total} участников — список ограничен "
                "(аккаунт, вероятно, не состоит в чате)."
            )

        no_photo = 0
        no_username = 0
        deleted = 0
        bots = 0
        lang_counts: dict[str, int] = {}
        for user in users:
            photo = getattr(user, "photo", None)
            if photo is None or type(photo).__name__ == "UserProfilePhotoEmpty":
                no_photo += 1
            username = getattr(user, "username", None)
            if not username:
                usernames = getattr(user, "usernames", None) or []
                if not any(getattr(item, "username", None) for item in usernames):
                    no_username += 1
            if getattr(user, "deleted", False):
                deleted += 1
            if getattr(user, "bot", False):
                bots += 1
            code = (getattr(user, "lang_code", None) or "").strip().lower()
            if code:
                bucket = "ru" if code.startswith("ru") else "en" if code.startswith("en") else "other"
                lang_counts[bucket] = lang_counts.get(bucket, 0) + 1

        usernames: set[str] = set()
        for user in users:
            if getattr(user, "bot", False) or getattr(user, "deleted", False):
                continue
            username = getattr(user, "username", None)
            if username:
                usernames.add(username)
            for item in getattr(user, "usernames", None) or []:
                alias = getattr(item, "username", None)
                if alias:
                    usernames.add(alias)
        if len(self._participant_usernames) > 200:
            self._participant_usernames.clear()
        self._participant_usernames[target["key"]] = usernames

        lang_total = sum(lang_counts.values())
        lang_distribution = (
            {k: round(v / lang_total * 100, 1) for k, v in lang_counts.items()}
            if lang_total
            else None
        )
        lang_top = max(lang_counts, key=lang_counts.get) if lang_counts else None

        quality.update(
            {
                "available": True,
                "participants_sampled": sampled,
                "no_photo_count": no_photo,
                "no_photo_percent": round(no_photo / sampled * 100, 1),
                "no_username_count": no_username,
                "no_username_percent": round(no_username / sampled * 100, 1),
                "deleted_count": deleted,
                "deleted_percent": round(deleted / sampled * 100, 1),
                "bots_count": bots,
                "bots_percent": round(bots / sampled * 100, 1),
                "lang_top": lang_top,
                "lang_distribution": lang_distribution,
                "sampling_note": sampling_note,
            }
        )
        return quality

    def _entity_warnings(self, entity: dict[str, Any]) -> list[str]:
        warnings = []
        if entity.get("scam"):
            warnings.append("Telegram официально помечает ресурс как скам.")
        if entity.get("fake"):
            warnings.append("Telegram официально помечает ресурс как фейк.")
        if entity.get("restricted"):
            warnings.append("На ресурс наложены ограничения Telegram.")
        return warnings
