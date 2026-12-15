"""Контракт API: какие поля и флаги обязан отдавать /api/analyze.

Тесты не ходят в Telegram: подменяем сетевые методы анализатора.
Так мы фиксируем форму ответа, на которую опирается фронтенд.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from telethon import errors

from backend.analyzer import TelegramAnalyzer, _capabilities


def make_analyzer(**kwargs) -> TelegramAnalyzer:
    return TelegramAnalyzer(
        api_id=1,
        api_hash="0" * 32,
        session_string="",
        **kwargs,
    )


def fake_posts(count=40, views=10000):
    now = datetime.now(timezone.utc)
    return [
        {
            "views": views + index * 100,
            "reactions": 20,
            "forwards": 3,
            "comments": 1,
            "date": now - timedelta(days=index * 2 + 1),
            "author": None,
            "text": "Биткоин и трейдинг: обзор рынка",
        }
        for index in range(count)
    ]


class FakeChannel:
    """Минимальный двойник Telethon-сущности канала."""

    broadcast = True
    title = "Крипто-сигналы"
    username = "crypto"
    verified = False
    scam = False
    fake = False
    restricted = False
    left = False
    photo = object()
    date = datetime(2024, 1, 1, tzinfo=timezone.utc)
    participants_count = 100000
    id = 1


def test_response_has_all_documented_fields(monkeypatch):
    analyzer = make_analyzer()

    async def fake_collect_windowed(target, entity):
        return fake_posts(), None, False

    async def fake_full_channel(channel):
        class Full:
            about = "Сигналы по биткоину, трейдингу и альткоинам"
            participants_count = 100000
            available_reactions = None
            linked_chat_id = None

        return Full()

    monkeypatch.setattr(analyzer, "_collect_posts_windowed", fake_collect_windowed)
    analyzer.client = type(
        "FakeClient",
        (),
        {"__call__": staticmethod(lambda request: fake_full_channel(None))},
    )()

    result = asyncio.run(analyzer._analyze_channel({"key": "crypto", "display": "@crypto"}, FakeChannel()))

    for field in (
        "input",
        "cached",
        "analyzed_at",
        "cache_ttl_seconds",
        "entity",
        "capabilities",
        "stats",
        "period",
        "theme",
        "ad",
        "risk",
        "chat_quality",
        "bot_info",
        "notes",
        "warnings",
    ):
        assert field in result, field

    # Capabilities для канала
    assert result["capabilities"]["has_er"] is True
    assert result["capabilities"]["has_reach"] is True

    # Период
    period = result["period"]
    assert period["requested_days"] == 90
    assert isinstance(period["slices"], list)
    assert len(period["slices"]) == 3
    assert period["mature_posts"] > 0

    # Тематика и реклама
    assert result["theme"]["code"] == "crypto"
    assert result["theme"]["cpm"]["mid"] > 0
    ad = result["ad"]
    assert ad is not None
    assert ad["reach_estimate"] > 0
    assert ad["price"]["low"] < ad["price"]["high"]
    assert ad["cpm"]["mid"] == result["theme"]["cpm"]["mid"]

    # Статистика и риск
    assert result["stats"]["posts_analyzed"] == 40
    assert isinstance(result["risk"]["score"], int)
    assert 0 <= result["risk"]["score"] <= 100


def test_chat_response_has_no_er_and_no_ad(monkeypatch):
    analyzer = make_analyzer()

    async def fake_collect_windowed(target, entity):
        return fake_posts(count=20, views=500), None, False

    async def fake_quality(target, entity, posts):
        return {"available": False, "reason": "нет доступа"}

    class FakeChat:
        id = 2
        title = "Чат"
        username = "chat"
        participants_count = 5000
        left = False
        photo = None
        date = datetime(2024, 1, 1, tzinfo=timezone.utc)
        verified = False
        scam = False
        fake = False
        restricted = False

    class FakeClient:
        def __call__(self, request):
            # Анализатор ловит только RPCError: прочие исключения — баг.
            raise errors.RPCError(request, "нет доступа")

    analyzer.client = FakeClient()
    monkeypatch.setattr(analyzer, "_collect_posts_windowed", fake_collect_windowed)
    monkeypatch.setattr(analyzer, "_collect_chat_quality", fake_quality)

    result = asyncio.run(analyzer._analyze_group({"key": "chat", "display": "t.me/chat"}, FakeChat(), is_basic_group=False))

    assert result["capabilities"] == _capabilities("group")
    assert result["capabilities"]["has_er"] is False
    assert result["stats"]["er_percent"] is None
    assert result["ad"] is None
    assert result["period"] is not None
    assert result["theme"] is not None


def test_bot_response_has_null_metrics(monkeypatch):
    analyzer = make_analyzer()

    class FakeBot:
        id = 3
        first_name = "Бот"
        username = "bot"
        bot = True
        verified = False
        scam = False
        fake = False
        restricted = False
        left = False
        photo = None

    class FakeClient:
        def __call__(self, request):
            raise errors.RPCError(request, "нет данных")

    analyzer.client = FakeClient()
    result = asyncio.run(analyzer._analyze_bot({"key": "bot", "display": "@bot"}, FakeBot()))

    assert result["capabilities"]["has_views"] is False
    assert result["stats"] is None
    assert result["period"] is None
    assert result["theme"] is None
    assert result["ad"] is None


@pytest.mark.parametrize("kind", ["channel", "supergroup", "group", "bot", "user"])
def test_capabilities_shape_is_stable(kind):
    caps = _capabilities(kind)
    for key in ("has_subscribers", "has_views", "has_reactions", "has_er", "has_reach", "subscriber_label", "views_label"):
        assert key in caps


def test_live_smoke_script_is_syntactically_valid():
    """Скрипт живой проверки не должен ломаться от правок анализатора."""
    import ast
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / "scripts" / "smoke_live.py"
    assert script.exists()
    ast.parse(script.read_text(encoding="utf-8"))


# -- подписка и промокод ---------------------------------------------------


def test_ad_exposes_auto_ctr_from_theme(monkeypatch):
    """CTR считает сервер по тематике — фронтенд его не выбирает."""

    analyzer = make_analyzer()

    async def fake_collect_windowed(target, entity):
        return fake_posts(), None, False

    class Full:
        about = "Сигналы по биткоину, трейдингу и альткоинам"
        participants_count = 100000
        available_reactions = None
        linked_chat_id = None

    class FakeClient:
        async def __call__(self, request):
            return Full()

    monkeypatch.setattr(analyzer, "_collect_posts_windowed", fake_collect_windowed)
    analyzer.client = FakeClient()

    result = asyncio.run(analyzer._analyze_channel({"key": "crypto", "display": "@crypto"}, FakeChannel()))
    ad = result["ad"]

    assert "ctr" in ad
    ctr = ad["ctr"]
    assert ctr["source"] == "theme"
    assert 0.3 <= ctr["percent"] <= 5.0
    assert ctr["clicks"] > 0
    assert ctr["cpc"] and ctr["cpc"] > 0
    assert "спрос" in ctr["reason"]

    # Диапазон темы не уже справочного и не выше него с запасом.
    from backend.themes import cpm_range

    crypto = cpm_range("crypto")
    theme_cpm = result["theme"]["cpm"]
    assert theme_cpm["low"] >= crypto["low"]
    assert theme_cpm["high"] <= crypto["high"]
    # Обе границы справочника снижены на 30%: это цена сделки, а не прайс.
    assert crypto["high"] == round(4800 * 0.7 / 10) * 10
    assert crypto["low"] == round(2000 * 0.7 / 10) * 10


def test_theme_cayload_more_than_humor(monkeypatch):
    """Дорогая ниша должна давать заметно более высокий CPM, чем дешёвая."""

    from backend.themes import cpm_range

    assert cpm_range("law")["mid"] > cpm_range("humor")["mid"] * 5


def test_subscription_defaults_are_free_with_three_analyses():
    from backend.subscriptions import SubscriptionStore

    store = SubscriptionStore(free_limit=3)
    snapshot = store.snapshot(123456)
    assert snapshot["plan"] == "free"
    assert snapshot["free_limit"] == 3
    assert snapshot["left"] == 3
    assert snapshot["is_premium"] is False


def test_promo_response_shape():
    from backend.subscriptions import SubscriptionStore

    store = SubscriptionStore(free_limit=3)
    ok, message, snapshot = store.redeem(555, "vvrstt")
    assert ok is True
    assert isinstance(message, str) and message
    for key in ("plan", "is_premium", "premium_forever", "free_limit", "used", "left"):
        assert key in snapshot, key


# -- тарифы за звёзды --------------------------------------------------------


def test_plans_for_ui_has_three_stars_tiers():
    from backend.payments import plans_for_ui

    plans = {plan["code"]: plan for plan in plans_for_ui()}
    assert plans["1m"]["stars"] == 300
    assert plans["3m"]["stars"] == 630 and plans["3m"]["discount"] == 30
    assert plans["12m"]["stars"] == 1800 and plans["12m"]["discount"] == 50
    # 300 ★ за месяц — базовая ставка, скидка считается от неё.
    assert plans["3m"]["base_stars"] == 900
    assert plans["12m"]["saved_stars"] == 1800


def test_checkout_payload_is_bound_to_user_and_plan():
    from backend.payments import build_payload, parse_payload

    payload = build_payload(777, "12m", now=1)
    user_id, plan_code, _ = parse_payload(payload)
    assert user_id == 777
    assert plan_code == "12m"


def test_analyze_response_counts_subscription(monkeypatch):
    """Успешный анализ списывает одну попытку из трёх."""

    from backend.subscriptions import SubscriptionStore

    store = SubscriptionStore(free_limit=3)
    assert store.snapshot(1)["left"] == 3
    assert store.can_analyze(1)[0] is True
    assert store.commit_analysis(1)["left"] == 2


def test_paid_subscription_shows_in_snapshot():
    from backend.subscriptions import SubscriptionStore

    store = SubscriptionStore(free_limit=3)
    _, _, snapshot = store.apply_purchase(5, 12, charge_id="x", plan_code="12m", stars=1800)
    assert snapshot["is_premium"] is True
    assert snapshot["left"] is None
    assert snapshot["can_buy"] is False
    assert snapshot["last_purchase"] == "12m"


# -- пакетная проверка -------------------------------------------------------


def test_batch_summary_is_compact_and_complete():
    """Пачка отдаёт срез для решения, а не полный отчёт на мегабайты."""

    from backend.main import _batch_summary

    result = {
        "input": "@crypto",
        "entity": {"title": "Крипта", "username": "crypto", "type": "channel", "subscribers": 50000},
        "stats": {"median_views": 9000, "er_percent": 7.5},
        "period": {"mature_median_views": 10000, "trend": {"change_percent": -22}},
        "theme": {"label": "Крипта / трейдинг", "code": "crypto", "cpm": {"low": 1400, "mid": 2380, "high": 3360}},
        "ad": {
            "price": {"low": 5600, "mid": 9500, "high": 13500},
            "reach_estimate": 4000,
            "ad_load": {"share_percent": 35, "drop_percent": 66.7},
            "ctr": {"percent": 2, "cpc": 119},
        },
        "risk": {"score": 30, "label": "Низкий"},
        "analyzed_at": "2026-12-09T10:00:00Z",
    }
    summary = _batch_summary(result)

    for field in (
        "title",
        "username",
        "subscribers",
        "median_views",
        "er_percent",
        "theme",
        "cpm",
        "price",
        "ad_share_percent",
        "ad_drop_percent",
        "reach_for_ads",
        "ctr_percent",
        "cpc",
        "risk_score",
        "trend_percent",
    ):
        assert field in summary, field

    assert summary["title"] == "Крипта"
    assert summary["median_views"] == 10000  # зрелая медиана важнее общей
    assert summary["ad_share_percent"] == 35
    assert summary["trend_percent"] == -22
    assert summary["risk_score"] == 30
    # Компактно: один канал — сотни байт, а не килобайты.
    assert len(str(summary)) < 1200


def test_batch_summary_survives_missing_fields():
    from backend.main import _batch_summary

    summary = _batch_summary({"input": "@bare"})
    assert summary["input"] == "@bare"
    assert summary["title"] is None
    assert summary["price"] == {"low": None, "mid": None, "high": None}


def test_batch_pause_exists():
    """Пауза между каналами защищает от flood_wait — константа должна быть."""

    from backend.main import BATCH_PAUSE_SECONDS

    assert 0.5 <= BATCH_PAUSE_SECONDS <= 5
