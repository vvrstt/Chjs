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
