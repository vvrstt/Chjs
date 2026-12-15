"""Тесты подписки за звёзды: тарифы, скидки, payload, зачисление."""

from datetime import datetime, timezone
from types import SimpleNamespace

from backend.payments import (
    INVOICE_TTL_SECONDS,
    PLAN_BY_CODE,
    PLANS,
    STARS_PER_MONTH,
    base_price,
    build_payload,
    parse_payload,
    plan_period,
    plans_for_ui,
    purchase_from_payment,
    purchase_from_transaction,
    savings,
)
from backend.subscriptions import SubscriptionStore


# -- тарифы ------------------------------------------------------------------


def test_three_plans_with_expected_prices():
    codes = [plan["code"] for plan in PLANS]
    assert codes == ["1m", "3m", "12m"]
    assert PLAN_BY_CODE["1m"]["stars"] == 300
    assert PLAN_BY_CODE["3m"]["stars"] == 630
    assert PLAN_BY_CODE["12m"]["stars"] == 1800


def test_month_costs_300_stars():
    assert STARS_PER_MONTH == 300
    for plan in PLANS:
        assert base_price(plan["months"]) == plan["months"] * 300


def test_three_months_has_30_percent_discount():
    plan = PLAN_BY_CODE["3m"]
    assert plan["discount"] == 30
    # 900 × 0.7 = 630 — ровно 30 %.
    assert plan["stars"] == 630
    assert savings(plan) == 270


def test_year_has_50_percent_discount():
    plan = PLAN_BY_CODE["12m"]
    assert plan["discount"] == 50
    assert plan["stars"] == 1800
    assert savings(plan) == 1800


def test_discounts_per_month_are_ordered():
    per_month = [PLAN_BY_CODE[code]["stars"] / PLAN_BY_CODE[code]["months"] for code in ("1m", "3m", "12m")]
    assert per_month == sorted(per_month, reverse=True)
    assert per_month[0] == 300


def test_plan_period_is_30_days_per_month():
    assert plan_period(1).days == 30
    assert plan_period(3).days == 90
    assert plan_period(12).days == 360


def test_plans_for_ui_shape():
    plans = plans_for_ui()
    assert len(plans) == 3
    for plan in plans:
        for key in ("code", "months", "stars", "discount", "title", "short", "popular", "note", "saved_stars", "per_month"):
            assert key in plan, key
    assert sum(1 for plan in plans if plan["popular"]) == 1


def test_invoice_ttl_is_an_hour():
    assert INVOICE_TTL_SECONDS == 3600


# -- payload и сборка покупки ------------------------------------------------


def test_payload_roundtrip():
    payload = build_payload(123456789, "3m", now=1700000000)
    assert payload == "sub:123456789:3m:1700000000"
    assert parse_payload(payload) == (123456789, "3m", 1700000000)


def test_payload_rejects_garbage():
    for bad in (None, "", "sub:", "sub:1:2", "sub:abc:1m:1", "sub:1:9m:1", "sub:-5:1m:1", "pay:1:1m:1"):
        assert parse_payload(bad) is None, bad


def _payment(payload="sub:42:3m:1700000000", amount=630, charge="ch-1"):
    return SimpleNamespace(
        invoice_payload=payload,
        total_amount=amount,
        currency="XTR",
        telegram_payment_charge_id=charge,
    )


def test_purchase_from_successful_payment():
    purchase = purchase_from_payment(_payment())
    assert purchase is not None
    assert purchase.user_id == 42
    assert purchase.months == 3
    assert purchase.stars == 630
    assert purchase.charge_id == "ch-1"


def test_purchase_rejects_wrong_amount():
    """Нельзя засчитать оплату, если сумма не совпадает с тарифом."""

    assert purchase_from_payment(_payment(amount=1)) is None
    assert purchase_from_payment(_payment(amount=1200)) is None


def test_purchase_rejects_foreign_payload():
    assert purchase_from_payment(_payment(payload="donate:42:1")) is None
    assert purchase_from_payment(_payment(payload="sub:42:24m:1")) is None


def _transaction(amount=630, payload="sub:42:3m:1700000000", user_id=42, tid="tx-1"):
    return SimpleNamespace(
        id=tid,
        amount=amount,
        date=datetime(2026, 12, 1, tzinfo=timezone.utc),
        source=SimpleNamespace(user=SimpleNamespace(id=user_id), invoice_payload=payload),
        receiver=None,
    )


def test_purchase_from_star_transaction():
    purchase = purchase_from_transaction(_transaction())
    assert purchase is not None
    assert purchase.user_id == 42
    assert purchase.months == 3


def test_transaction_ignores_refunds_and_foreign_users():
    assert purchase_from_transaction(_transaction(amount=-210)) is None
    assert purchase_from_transaction(_transaction(user_id=99)) is None
    assert purchase_from_transaction(SimpleNamespace(id="x", amount=210, source=None, date=None)) is None


# -- зачисление срока --------------------------------------------------------


class Clock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_store():
    clock = Clock()
    return SubscriptionStore(free_limit=3, now=clock), clock


def test_purchase_activates_premium_for_90_days():
    store, clock = make_store()
    ok, message, snapshot = store.apply_purchase(42, 3, charge_id="ch-1", plan_code="3m", stars=210)
    assert ok is True
    assert snapshot["is_premium"] is True
    assert "до" in message
    assert snapshot["stars_paid"] == 210
    assert snapshot["last_purchase"] == "3m"
    assert snapshot["can_buy"] is False
    # 3 месяца × 30 дней.
    assert snapshot["premium_until"] - clock.now == 90 * 86400


def test_purchase_lifts_weekly_limit_immediately():
    store, _ = make_store()
    for _ in range(3):
        store.commit_analysis(1)
    assert store.can_analyze(1)[0] is False
    store.apply_purchase(1, 1, charge_id="ch-9", stars=100)
    assert store.can_analyze(1)[0] is True


def test_same_charge_is_not_applied_twice():
    store, clock = make_store()
    first = store.apply_purchase(7, 1, charge_id="ch-x", stars=100)[2]
    twice = store.apply_purchase(7, 1, charge_id="ch-x", stars=100)
    assert twice[0] is False
    assert store.snapshot(7)["premium_until"] == first["premium_until"], "срок не должен удвоиться"
    assert store.snapshot(7)["stars_paid"] == 100


def test_second_purchase_extends_current_period():
    store, clock = make_store()
    store.apply_purchase(8, 1, charge_id="a", stars=100)
    store.apply_purchase(8, 12, charge_id="b", stars=600)
    snapshot = store.snapshot(8)
    assert snapshot["premium_until"] - clock.now == 390 * 86400
    assert snapshot["stars_paid"] == 700


def test_free_user_extension_starts_now():
    store, clock = make_store()
    clock.advance(1000)
    snapshot = store.apply_purchase(9, 1, charge_id="c", stars=100)[2]
    assert snapshot["premium_until"] - clock.now == 30 * 86400


def test_lifetime_promo_is_not_shortened_by_purchase():
    store, _ = make_store()
    store.redeem(10, "vvrstt")
    store.apply_purchase(10, 1, charge_id="d", stars=100)
    snapshot = store.snapshot(10)
    assert snapshot["premium_forever"] is True
    assert snapshot["is_premium"] is True
    assert snapshot["stars_paid"] == 100


def test_charge_list_is_bounded():
    store, _ = make_store()
    for index in range(60):
        store.apply_purchase(11, 1, charge_id=f"c{index}", stars=100)
    assert len(store.get(11).charges) <= 40


def test_premium_expires_after_paid_period():
    store, clock = make_store()
    store.apply_purchase(12, 1, charge_id="e", stars=100)
    assert store.snapshot(12)["is_premium"] is True
    clock.advance(31 * 86400)
    snapshot = store.snapshot(12)
    assert snapshot["is_premium"] is False
    assert snapshot["can_buy"] is True
    assert snapshot["left"] == 3, "после окончания подписки снова 3 бесплатных"
