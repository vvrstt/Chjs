"""Подписки и недельный лимит анализов — без базы данных.

Контекст: бэкенд живёт на бесплатном Render (1 процесс, 512 МБ, эфемерная
файловая система; SQLite на диске использовать нельзя). Значит состояние
подписки должно (а) переживать рестарт контейнера и (б) не занимать диск.

Решение — журнал в Telegram. У бота уже есть канал общения с пользователем,
и он же становится хранилищем: на каждого пользователя заводится одно
служебное сообщение с JSON-снимком, которое бот переписывает при изменениях.

  * нет TELEGRAM_STORE_CHAT_ID — журнал живёт только в памяти (dev/local);
  * есть — снимки пишутся в служебный чат, message_id кэшируется в памяти.

Почему одно сообщение на пользователя, а не строка в БД: запись — это
O(1) вызов sendMessage/editMessageText, чтение — из памяти процесса,
а после рестарта журнал восстанавливается из закреплённого сообщения-индекса
(см. docs/SUBSCRIPTION-RU.md). Никаких миграций и внешних сервисов.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

logger = logging.getLogger("chjs.subscriptions")

WEEK_SECONDS = 7 * 24 * 3600

# Промокоды: код -> срок действия премиума.
# None = пожизненно (так задумано для владельца сервиса).
PROMOCODES: dict[str, str | None] = {
    "vvrstt": None,
}


@dataclass
class UserPlan:
    """Состояние пользователя. Всё, что нужно для лимита и UI."""

    user_id: int
    plan: str = "free"  # free | premium
    premium_forever: bool = False
    premium_until: float | None = None
    promo_used: str | None = None
    # Недельное окно: начало окна и сколько анализов в нём сделано.
    window_start: float = 0.0
    used: int = 0
    total_analyses: int = 0
    updated_at: float = 0.0
    message_id: int | None = None
    # Оплаты звёздами: id платежей (для дедупликации) и сумма в звёздах.
    charges: list[str] = field(default_factory=list)
    stars_paid: int = 0
    last_purchase: str | None = None

    @property
    def is_premium(self) -> bool:
        return self.is_premium_at(time.time())

    def is_premium_at(self, now: float) -> bool:
        """Срок проверяем по переданным часам: store умеет подменять время."""

        if self.premium_forever:
            return True
        return bool(self.premium_until and self.premium_until > now)

    def snapshot(self, *, free_limit: int, now: float | None = None) -> dict[str, Any]:
        """Публичное состояние для фронтенда — без служебных полей."""

        current = now if now is not None else time.time()
        premium = self.is_premium_at(current)
        window_start = self.window_start or current
        resets_in = max(0, int(window_start + WEEK_SECONDS - current))
        used = 0 if premium else min(self.used, free_limit)
        left = None if premium else max(0, free_limit - used)
        return {
            "plan": "premium" if premium else "free",
            "is_premium": premium,
            "premium_forever": self.premium_forever,
            "premium_until": self.premium_until,
            "free_limit": free_limit,
            "used": used,
            "left": left,
            "resets_in_seconds": resets_in,
            "resets_at": int(window_start + WEEK_SECONDS),
            "total_analyses": self.total_analyses,
            "promo_used": self.promo_used,
            "stars_paid": self.stars_paid,
            "last_purchase": self.last_purchase,
            "can_buy": not premium,
        }


class SubscriptionStore:
    """Журнал подписок в памяти + опциональный бэкенд в Telegram."""

    def __init__(
        self,
        *,
        free_limit: int = 20,
        persist: Callable[[UserPlan], None] | None = None,
        load: Callable[[int], UserPlan | None] | None = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.free_limit = max(0, free_limit)
        self._plans: dict[int, UserPlan] = {}
        self._persist = persist
        self._load = load
        self._now = now

    # -- чтение ------------------------------------------------------------

    def get(self, user_id: int) -> UserPlan:
        plan = self._plans.get(user_id)
        if plan is None:
            plan = (self._load(user_id) if self._load else None) or UserPlan(user_id=user_id)
            self._plans[user_id] = plan
        plan = self._roll_window(plan)
        return plan

    def snapshot(self, user_id: int) -> dict[str, Any]:
        return self.get(user_id).snapshot(free_limit=self.free_limit, now=self._now())

    def _roll_window(self, plan: UserPlan) -> UserPlan:
        """Сбрасывает счётчик, если неделя истекла. Возвращает тот же объект."""

        current = self._now()
        if plan.window_start <= 0:
            plan.window_start = current
            plan.used = 0
            return plan
        if current - plan.window_start >= WEEK_SECONDS:
            # Новое окно начинается с момента первой проверки после сброса,
            # а не «на границе» — иначе пользователь теряет дни простоя.
            plan.window_start = current
            plan.used = 0
            self._save(plan)
        return plan

    # -- лимит -------------------------------------------------------------

    def can_analyze(self, user_id: int) -> tuple[bool, dict[str, Any]]:
        """Можно ли запускать анализ. Ничего не тратит.

        Квоту списываем только после успешного анализа: опечатка в ссылке
        или упавший Telegram не должны съедать бесплатную попытку.
        """

        plan = self.get(user_id)
        snapshot = plan.snapshot(free_limit=self.free_limit, now=self._now())
        return (plan.is_premium_at(self._now()) or plan.used < self.free_limit), snapshot

    def commit_analysis(self, user_id: int) -> dict[str, Any]:
        """Списывает одну попытку после успешного анализа."""

        plan = self.get(user_id)
        if not plan.is_premium_at(self._now()):
            plan.used += 1
        plan.total_analyses += 1
        plan.updated_at = self._now()
        self._save(plan)
        return plan.snapshot(free_limit=self.free_limit, now=self._now())

    # -- промокод ----------------------------------------------------------

    def redeem(self, user_id: int, code: str) -> tuple[bool, str, dict[str, Any]]:
        """Активирует промокод. Возвращает (успех, сообщение, состояние)."""

        plan = self.get(user_id)
        normalized = (code or "").strip().lower().lstrip("@")
        if not normalized:
            return False, "Введите промокод.", plan.snapshot(free_limit=self.free_limit)
        if normalized not in PROMOCODES:
            return False, "Такого промокода нет. Проверьте написание.", plan.snapshot(free_limit=self.free_limit)
        if plan.promo_used:
            if plan.promo_used == normalized:
                return False, "Этот промокод уже активирован.", plan.snapshot(free_limit=self.free_limit)
            return False, "Промокод уже использован — повторно активировать нельзя.", plan.snapshot(free_limit=self.free_limit)

        duration = PROMOCODES[normalized]
        plan.plan = "premium"
        plan.promo_used = normalized
        plan.updated_at = self._now()
        if duration is None:
            plan.premium_forever = True
            plan.premium_until = None
            message = "Готово: премиум навсегда. Анализов без ограничений."
        else:
            raised_until = max(plan.premium_until or 0, self._now())
            plan.premium_until = raised_until + _parse_duration(duration)
            message = f"Готово: премиум до {_format_date(plan.premium_until)}."
        self._save(plan)
        logger.info("Промокод %s активирован пользователем %s", normalized, user_id)
        return True, message, plan.snapshot(free_limit=self.free_limit)


    def apply_ticket(
        self,
        user_id: int,
        *,
        promo: str,
        forever: bool,
        until: float | None,
    ) -> None:
        """Восстанавливает премиум по «билету» после рестарта сервера.

        Срок из билета абсолютный: повторное применение не продлевает
        период. Уже активный премиум (в т.ч. оплаченный звёздами) не
        трогаем.
        """
        plan = self.get(user_id)
        if plan.is_premium_at(self._now()):
            return
        plan.plan = "premium"
        plan.promo_used = promo
        plan.premium_forever = forever
        plan.premium_until = None if forever else until
        plan.updated_at = self._now()
        self._save(plan)

    # -- покупка за звёзды -------------------------------------------------

    def apply_purchase(self, user_id: int, months: int, *, charge_id: str,
                       plan_code: str = "", stars: int = 0) -> tuple[bool, str, dict[str, Any]]:
        """Зачисляет оплаченный срок. Повторный charge_id игнорируется.

        Telegram может доставить `successful_payment` дважды (редирект,
        повторная попытка воркера), а реестр звёзд читается при каждом
        рестарте — поэтому дедупликация обязательна, иначе каждый рестарт
        продлевал бы подписку заново.
        """

        plan = self.get(user_id)
        if charge_id and charge_id in plan.charges:
            return False, "Этот платёж уже учтён.", plan.snapshot(free_limit=self.free_limit)

        now = self._now()
        # Платный срок не отменяет пожизненный премиум из промокода.
        if not plan.premium_forever:
            base = plan.premium_until if plan.premium_until and plan.premium_until > now else now
            plan.premium_until = base + months * 30 * 86400
            plan.plan = "premium"

        if charge_id:
            plan.charges.append(charge_id)
            # Не даём списку расти бесконечно у одного пользователя.
            if len(plan.charges) > 40:
                plan.charges = plan.charges[-40:]

        plan.stars_paid += max(0, stars)
        if plan_code:
            plan.last_purchase = plan_code
        plan.updated_at = now
        self._save(plan)
        logger.info(
            "Оплата %s ★: пользователь %s, план %s, до %s",
            stars, user_id, plan_code, plan.premium_until,
        )
        until = _format_date(plan.premium_until) if not plan.premium_forever else "навсегда"
        return True, f"Подписка оплачена. Премиум до {until}.", plan.snapshot(
            free_limit=self.free_limit, now=now
        )

    def has_charge(self, user_id: int, charge_id: str) -> bool:
        if not charge_id:
            return False
        return charge_id in self.get(user_id).charges

    # -- служебное ---------------------------------------------------------

    def attach_message(self, user_id: int, message_id: int | None) -> None:
        """Запоминает id служебного сообщения в Telegram-журнале."""

        plan = self.get(user_id)
        plan.message_id = message_id
        plan.updated_at = self._now()
        self._save(plan)

    def _save(self, plan: UserPlan) -> None:
        plan.updated_at = plan.updated_at or self._now()
        if self._persist is None:
            return
        try:
            self._persist(plan)
        except Exception:  # noqa: BLE001 - журнал не должен ронять запрос
            logger.warning("Не удалось записать подписку %s в журнал", plan.user_id, exc_info=True)

    def dump(self) -> list[dict[str, Any]]:
        return [asdict(plan) for plan in self._plans.values()]

    @property
    def total_users(self) -> int:
        return len(self._plans)


def _parse_duration(value: str | int | float) -> float:
    """'30d' / '12h' / 3600 (секунды) -> секунды."""

    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().lower()
    if text.endswith("d"):
        return float(text[:-1]) * 86400
    if text.endswith("h"):
        return float(text[:-1]) * 3600
    return float(text)


def _format_date(timestamp: float | None) -> str:
    if not timestamp:
        return "—"
    return time.strftime("%d.%m.%Y", time.gmtime(timestamp))


def plan_to_json(plan: UserPlan) -> str:
    return json.dumps(asdict(plan), ensure_ascii=False, separators=(",", ":"))


def plan_from_json(raw: str) -> UserPlan | None:
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or not data.get("user_id"):
        return None
    known = {key: data[key] for key in UserPlan.__dataclass_fields__ if key in data}
    return UserPlan(**known)


@dataclass
class TelegramJournal:
    """Хранилище журнала в служебном Telegram-чате.

    Бот пишет по одному сообщению на пользователя (JSON) и редактирует его
    при изменениях. `send` возвращает message_id, `edit` обновляет текст.

    Реализация вызовов намеренно не тянет aiogram: store не должен зависеть
    от жизненного цикла бота и легко тестируется подменой транспорта.
    """

    chat_id: str
    send: Callable[[str, str], int]  # (chat_id, text) -> message_id
    edit: Callable[[str, int, str], None]  # (chat_id, message_id, text) -> None
    _cache: dict[int, int] = field(default_factory=dict)

    def bind(self, plan: UserPlan) -> UserPlan | None:
        plan.message_id = self._cache.get(plan.user_id, plan.message_id)
        return plan

    def persist(self, plan: UserPlan) -> None:
        text = plan_to_json(plan)
        message_id = plan.message_id or self._cache.get(plan.user_id)
        if not message_id:
            message_id = self.send(self.chat_id, text)
            plan.message_id = message_id
            self._cache[plan.user_id] = message_id
            return
        try:
            self.edit(self.chat_id, message_id, text)
        except Exception:  # noqa: BLE001 - сообщение могли удалить
            logger.info("Журнал: редактирование не удалось, отправляю новое сообщение")
            message_id = self.send(self.chat_id, text)
            plan.message_id = message_id
            self._cache[plan.user_id] = message_id
