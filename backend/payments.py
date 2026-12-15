"""Подписка за Telegram Stars: тарифы, скидки и активация после оплаты.

Звёзды — внутренняя валюта Telegram, поэтому платёж проходит без внешнего
эквайринга: выставляем счёт в XTR, Telegram проводит оплату, бот получает
`successful_payment` с payload и зачисляет срок подписки.

Цены (звёзды, месяц = 300 ★):
  * 1 месяц — 300 ★ (без скидки);
  * 3 месяца — 630 ★ вместо 900 ★ (−30 %);
  * 12 месяцев — 1800 ★ вместо 3600 ★ (−50 %).

Скидка считается от базовой ставки 300 ★/мес и округляется вниз до целой
звезды — списываем в пользу пользователя, а не в свою.

Восстановление после рестарта: Render не хранит диск, а платёж переживает
рестарт. Источник истины для покупок — реестр звёздных транзакций бота
(`getStarTransactions`): у входящего платежа есть `invoice_payload` с
`user_id` и планом, так что срок подписки можно пересобрать с нуля.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

# Базовая цена месяца в звёздах.
STARS_PER_MONTH = 300

# Планы: ключ, месяцев, тариф в звёздах, скидка в процентах.
PLANS: list[dict[str, Any]] = [
    {
        "code": "1m",
        "months": 1,
        "stars": 300,
        "discount": 0,
        "title": "Месяц",
        "short": "1 мес",
        "popular": False,
        "note": "Полный доступ на 30 дней",
    },
    {
        "code": "3m",
        "months": 3,
        "stars": 630,
        "discount": 30,
        "title": "3 месяца",
        "short": "3 мес",
        "popular": True,
        "note": "Скидка 30 % · 210 ★ в месяц",
    },
    {
        "code": "12m",
        "months": 12,
        "stars": 1800,
        "discount": 50,
        "title": "Год",
        "short": "12 мес",
        "popular": False,
        "note": "Скидка 50 % · 150 ★ в месяц",
    },
]

PLAN_BY_CODE: dict[str, dict[str, Any]] = {plan["code"]: plan for plan in PLANS}

# Инвойс живёт 1 час: за это время платёж не «зависнет» в реестре навсегда.
INVOICE_TTL_SECONDS = 3600


@dataclass(frozen=True)
class Period:
    """Период подписки в терминах, понятных фронтенду."""

    months: int
    days: int
    label: str


def plan_period(months: int) -> Period:
    """Месяц = 30 дней — так короче и предсказуемее для рекуррентности."""

    return Period(months=months, days=months * 30, label=f"{months * 30} дней")


def base_price(months: int) -> int:
    return months * STARS_PER_MONTH


def savings(plan: dict[str, Any]) -> int:
    """Сколько звёзд экономит пользователь на этом плане."""

    return base_price(plan["months"]) - plan["stars"]


def build_payload(user_id: int, plan_code: str, *, now: float | None = None) -> str:
    """Payload инвойса: id пользователя, план и время выставления счёта.

    Пользователь должен опознаваться без подписи в URL — payload уходит
    в Telegram и возвращается как есть. Достаточно `user_id` (он не секрет),
    потому что покупку подтверждает сам Telegram платёжным событием.
    """

    created = int(now if now is not None else _now_ts())
    return f"sub:{user_id}:{plan_code}:{created}"


def parse_payload(payload: str | None) -> tuple[int, str, int] | None:
    """Обратный разбор. Возвращает (user_id, plan_code, created) или None."""

    if not payload or not payload.startswith("sub:"):
        return None
    parts = payload.split(":")
    if len(parts) != 4:
        return None
    _, raw_user, plan_code, raw_created = parts
    if plan_code not in PLAN_BY_CODE:
        return None
    try:
        user_id = int(raw_user)
        created = int(raw_created)
    except ValueError:
        return None
    if user_id <= 0:
        return None
    return user_id, plan_code, created


def _now_ts() -> float:
    return datetime.now(timezone.utc).timestamp()


@dataclass
class StarPurchase:
    """Одна покупка подписки — то, что нужно для продления срока."""

    user_id: int
    plan_code: str
    months: int
    stars: int
    charge_id: str
    paid_at: float

    def as_journal_event(self) -> dict[str, Any]:
        return {
            "type": "stars",
            "user_id": self.user_id,
            "plan": self.plan_code,
            "months": self.months,
            "stars": self.stars,
            "charge_id": self.charge_id,
            "paid_at": self.paid_at,
        }


def purchase_from_payment(payment: Any) -> StarPurchase | None:
    """Собирает покупку из aiogram `SuccessfulPayment`.

    Возвращает None, если платёж не наш (другой payload) или сумма
    не совпадает с тарифом — такой платёж нельзя засчитывать молча.
    """

    parsed = parse_payload(getattr(payment, "invoice_payload", None))
    if parsed is None:
        return None
    user_id, plan_code, _ = parsed
    plan = PLAN_BY_CODE[plan_code]
    amount = int(getattr(payment, "total_amount", 0) or 0)
    if amount != plan["stars"]:
        return None
    return StarPurchase(
        user_id=user_id,
        plan_code=plan_code,
        months=plan["months"],
        stars=amount,
        charge_id=str(getattr(payment, "telegram_payment_charge_id", "") or ""),
        paid_at=_now_ts(),
    )


def purchase_from_transaction(transaction: Any) -> StarPurchase | None:
    """Покупка из `getStarTransactions` — для восстановления после рестарта.

    В реестре у нас только входящие платежи от пользователей (`source`
    с типом `user` и нашим `invoice_payload`).
    """

    amount = int(getattr(transaction, "amount", 0) or 0)
    # Входящий платёж приходит положительным; возвраты — отрицательные.
    if amount <= 0:
        return None
    partner = getattr(transaction, "source", None)
    if partner is None:
        return None
    user = getattr(partner, "user", None)
    if user is None:
        return None
    parsed = parse_payload(getattr(partner, "invoice_payload", None))
    if parsed is None:
        return None
    user_id, plan_code, _ = parsed
    if int(getattr(user, "id", 0) or 0) != user_id:
        return None
    plan = PLAN_BY_CODE[plan_code]
    if amount != plan["stars"]:
        return None
    date = getattr(transaction, "date", None)
    paid_at = date.timestamp() if isinstance(date, datetime) else _now_ts()
    return StarPurchase(
        user_id=user_id,
        plan_code=plan_code,
        months=plan["months"],
        stars=amount,
        charge_id=str(getattr(transaction, "id", "") or ""),
        paid_at=paid_at,
    )


def plans_for_ui() -> list[dict[str, Any]]:
    """Список тарифов для витрины в Mini App (без служебных полей)."""

    return [
        {
            "code": plan["code"],
            "months": plan["months"],
            "stars": plan["stars"],
            "discount": plan["discount"],
            "title": plan["title"],
            "short": plan["short"],
            "popular": plan["popular"],
            "note": plan["note"],
            "base_stars": base_price(plan["months"]),
            "saved_stars": savings(plan),
            "per_month": round(plan["stars"] / plan["months"], 1),
        }
        for plan in PLANS
    ]
