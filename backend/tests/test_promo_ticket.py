"""Билет промокода: выдача, проверка и восстановление после рестарта.

Подписки живут в памяти Render — раньше каждый деплой стирал активированные
промокоды. Билет подписывается секретом от токена бота, хранится у
пользователя и переживает рестарты; срок внутри абсолютный.
"""

from __future__ import annotations

import time

from backend.subscriptions import PROMOCODES, SubscriptionStore
from backend.tickets import issue_ticket, verify_ticket

SECRET = "test-secret"


def _issue(**kwargs) -> str:
    defaults = {"user_id": 42, "promo": "vvrstt", "forever": True, "until": None, "secret": SECRET}
    defaults.update(kwargs)
    return issue_ticket(**defaults)


# -- выдача и проверка -------------------------------------------------------

def test_roundtrip_forever_promo():
    ticket = _issue()
    data = verify_ticket(ticket, user_id=42, secret=SECRET, promocodes=PROMOCODES)
    assert data is not None
    assert data["promo"] == "vvrstt"
    assert data["forever"] is True
    assert data["until"] is None


def test_roundtrip_temp_promo_keeps_absolute_until():
    until = time.time() + 3600
    data = verify_ticket(
        _issue(forever=False, until=until),
        user_id=42,
        secret=SECRET,
        promocodes=PROMOCODES,
    )
    assert data is not None
    assert data["forever"] is False
    assert abs(data["until"] - until) < 1


def test_wrong_user_rejected():
    assert verify_ticket(_issue(), user_id=43, secret=SECRET, promocodes=PROMOCODES) is None


def test_tampered_signature_rejected():
    ticket = _issue()
    data, signature = ticket.rsplit(".", 1)
    forged = data + "." + ("0" if signature[0] != "0" else "1") + signature[1:]
    assert verify_ticket(forged, user_id=42, secret=SECRET, promocodes=PROMOCODES) is None


def test_wrong_secret_rejected():
    assert verify_ticket(_issue(), user_id=42, secret="other", promocodes=PROMOCODES) is None


def test_revoked_promo_rejected():
    # Код убрали из PROMOCODES — билет перестаёт действовать.
    assert verify_ticket(_issue(), user_id=42, secret=SECRET, promocodes={}) is None


def test_expired_temp_promo_rejected():
    ticket = _issue(forever=False, until=time.time() - 1)
    assert verify_ticket(ticket, user_id=42, secret=SECRET, promocodes=PROMOCODES) is None


def test_empty_inputs_rejected():
    assert verify_ticket(None, user_id=42, secret=SECRET, promocodes=PROMOCODES) is None
    assert verify_ticket("", user_id=42, secret=SECRET, promocodes=PROMOCODES) is None
    assert verify_ticket("no-dot", user_id=42, secret=SECRET, promocodes=PROMOCODES) is None
    assert _issue(secret="") == ""


# -- восстановление в хранилище ----------------------------------------------

def test_apply_ticket_restores_premium_after_restart():
    # Рестарт = новое пустое хранилище; билет возвращает премиум.
    store = SubscriptionStore(free_limit=3)
    assert store.snapshot(7)["is_premium"] is False
    store.apply_ticket(7, promo="vvrstt", forever=True, until=None)
    snap = store.snapshot(7)
    assert snap["is_premium"] is True
    assert snap["premium_forever"] is True
    assert snap["can_buy"] is False


def test_apply_ticket_does_not_extend_temp_period():
    # Срок в билете абсолютный: применение twice не сдвигает его.
    clock = {"now": 1_000_000.0}
    store = SubscriptionStore(free_limit=3, now=lambda: clock["now"])
    until = clock["now"] + 500
    store.apply_ticket(7, promo="temp", forever=False, until=until)
    store.apply_ticket(7, promo="temp", forever=False, until=until)
    assert store.get(7).premium_until == until


def test_temp_promo_expiry_opens_purchase():
    # Промокод кончился — премиум снимается, и пользователь снова может купить.
    clock = {"now": 1_000_000.0}
    store = SubscriptionStore(free_limit=3, now=lambda: clock["now"])
    store.apply_ticket(7, promo="temp", forever=False, until=clock["now"] + 100)
    assert store.snapshot(7)["is_premium"] is True
    clock["now"] += 101
    snap = store.snapshot(7)
    assert snap["is_premium"] is False
    assert snap["can_buy"] is True


def test_apply_ticket_keeps_paid_premium_intact():
    clock = {"now": 1_000_000.0}
    store = SubscriptionStore(free_limit=3, now=lambda: clock["now"])
    store.apply_ticket(7, promo="vvrstt", forever=True, until=None)
    # Оплаченный (или пожизненный) премиум не заменяется другим билетом.
    store.apply_ticket(7, promo="temp", forever=False, until=clock["now"] + 100)
    snap = store.snapshot(7)
    assert snap["premium_forever"] is True
    assert snap["premium_until"] is None
