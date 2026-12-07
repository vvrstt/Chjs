"""Тесты подписки: недельный лимит, промокод, персистентность журнала."""

import json

from backend.subscriptions import (
    PROMOCODES,
    SubscriptionStore,
    TelegramJournal,
    UserPlan,
    plan_from_json,
    plan_to_json,
)


class Clock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_store(free_limit: int = 3):
    clock = Clock()
    store = SubscriptionStore(free_limit=free_limit, now=clock)
    return store, clock


def test_free_user_gets_three_analyses_per_week():
    store, _ = make_store()
    assert store.snapshot(1)["left"] == 3
    for expected_left in (2, 1, 0):
        assert store.can_analyze(1)[0] is True
        assert store.commit_analysis(1)["left"] == expected_left
    allowed, snapshot = store.can_analyze(1)
    assert allowed is False
    assert snapshot["used"] == 3
    assert snapshot["plan"] == "free"


def test_failed_analysis_does_not_spend_quota():
    """Квоту тратит только успешный анализ — опечатка в ссылке бесплатна."""

    store, _ = make_store()
    for _ in range(10):
        assert store.can_analyze(1)[0] is True
    assert store.snapshot(1)["used"] == 0


def test_window_resets_after_a_week():
    store, clock = make_store()
    for _ in range(3):
        store.commit_analysis(1)
    assert store.can_analyze(1)[0] is False

    clock.advance(7 * 24 * 3600 - 10)
    assert store.can_analyze(1)[0] is False, "до конца недели ещё 10 секунд"

    clock.advance(20)
    assert store.can_analyze(1)[0] is True
    assert store.snapshot(1)["used"] == 0
    assert store.snapshot(1)["left"] == 3


def test_reset_message_is_human_readable():
    store, clock = make_store()
    store.commit_analysis(1)
    snapshot = store.snapshot(1)
    assert snapshot["resets_in_seconds"] > 0
    assert snapshot["resets_at"] > clock.now


def test_promocode_grants_lifetime_premium():
    store, _ = make_store()
    for _ in range(3):
        store.commit_analysis(1)

    # Лимит исчерпан, но промокод снимает ограничение.
    ok, message, snapshot = store.redeem(1, "vvrstt")
    assert ok is True
    assert "навсегда" in message.lower()
    assert snapshot["is_premium"] is True
    assert snapshot["premium_forever"] is True
    assert snapshot["left"] is None

    # Дальше анализов сколько угодно.
    for _ in range(10):
        assert store.can_analyze(1)[0] is True
        store.commit_analysis(1)
    assert store.snapshot(1)["total_analyses"] == 13


def test_promocode_is_case_insensitive_and_trims():
    store, _ = make_store()
    assert store.redeem(2, "  VVRSTT ")[0] is True
    assert store.snapshot(2)["promo_used"] == "vvrstt"


def test_promocode_cannot_be_reused():
    store, _ = make_store()
    assert store.redeem(3, "vvrstt")[0] is True
    ok, message, _ = store.redeem(3, "vvrstt")
    assert ok is False
    assert "уже" in message.lower()


def test_unknown_promocode_is_rejected():
    store, _ = make_store()
    ok, message, snapshot = store.redeem(4, "superpromo")
    assert ok is False
    assert "нет" in message.lower()
    assert snapshot["plan"] == "free"


def test_empty_promocode_is_rejected():
    store, _ = make_store()
    assert store.redeem(5, "   ")[0] is False


def test_promocodes_registry():
    assert "vvrstt" in PROMOCODES
    assert PROMOCODES["vvrstt"] is None, "None = пожизненный премиум"


def test_premium_is_per_user():
    store, _ = make_store()
    store.redeem(10, "vvrstt")
    assert store.snapshot(10)["is_premium"] is True
    assert store.snapshot(11)["is_premium"] is False
    assert store.snapshot(11)["left"] == 3


def test_plan_roundtrip_json():
    plan = UserPlan(user_id=99, plan="premium", premium_forever=True, used=2, total_analyses=7)
    restored = plan_from_json(plan_to_json(plan))
    assert restored is not None
    assert restored.user_id == 99
    assert restored.is_premium is True
    assert restored.total_analyses == 7


def test_plan_from_broken_json_is_none():
    assert plan_from_json("не json") is None
    assert plan_from_json(json.dumps({"plan": "free"})) is None


def test_journal_persists_via_send_and_edit():
    sent: list[tuple[str, str]] = []
    edits: list[tuple[int, str]] = []

    def send(chat_id: str, text: str) -> int:
        sent.append((chat_id, text))
        return 1000 + len(sent)

    def edit(chat_id: str, message_id: int, text: str) -> None:
        edits.append((message_id, text))

    journal = TelegramJournal(chat_id="-100", send=send, edit=edit)
    clock = Clock()
    store = SubscriptionStore(free_limit=3, persist=journal.persist, now=clock)

    store.commit_analysis(1)  # первая запись — новое сообщение
    assert len(sent) == 1
    assert json.loads(sent[0][1])["used"] == 1

    store.commit_analysis(1)  # дальше — редактируем то же сообщение
    assert len(sent) == 1
    assert len(edits) == 1
    assert json.loads(edits[0][1])["used"] == 2


def test_journal_survives_deleted_message():
    """Если сообщение удалили, журнал не должен падать — шлём новое."""

    sent: list[str] = []

    def send(chat_id: str, text: str) -> int:
        sent.append(text)
        return 5000 + len(sent)

    def edit(chat_id: str, message_id: int, text: str) -> None:
        raise RuntimeError("message to edit not found")

    journal = TelegramJournal(chat_id="-100", send=send, edit=edit)
    store = SubscriptionStore(free_limit=3, persist=journal.persist)
    store.commit_analysis(1)
    store.commit_analysis(1)
    assert len(sent) == 2


def test_persist_failure_does_not_break_request():
    def broken(plan):
        raise RuntimeError("сеть упала")

    store = SubscriptionStore(free_limit=3, persist=broken)
    assert store.can_analyze(1)[0] is True
    assert store.commit_analysis(1)["used"] == 1


def test_load_restores_plan_from_journal():
    def load(user_id: int):
        return UserPlan(user_id=user_id, plan="premium", premium_forever=True, used=3)

    store = SubscriptionStore(free_limit=3, load=load)
    assert store.snapshot(7)["is_premium"] is True
    assert store.snapshot(7)["left"] is None
