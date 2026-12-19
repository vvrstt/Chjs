"""Тесты скоринга и статистики: чистые функции, без Telethon-сети."""

import os
import time
from datetime import datetime, timedelta, timezone

from backend.analyzer import (
    TelegramAnalyzer,
    _audience_signals,
    _build_risk,
    _copy_paste_reaction_signal,
    _extract_contact,
    _language_distribution,
    _reach_step_signal,
    _scam_ad_signal,
    _text_language,
    _tier,
    _post_signals,
    _signal,
    _slice_signals,
    normalize_target,
)


def make_analyzer() -> TelegramAnalyzer:
    """Инстанс без подключения к сети: client создаётся, но не используется."""

    # StringSession("") — валидная пустая строка (как после StringSession()).
    # Без TELEGRAM_TESTS=1 и TELETHON_SESSION тесты не трогают сеть.
    return TelegramAnalyzer(
        api_id=int(os.getenv("API_ID", "1")),
        api_hash=os.getenv("API_HASH", "0" * 32),
        session_string=os.getenv("TELETHON_SESSION", ""),
        posts_limit=50,
        participants_limit=100,
    )


def test_analyzer_cooldown_flags():
    analyzer = make_analyzer()
    assert analyzer.in_cooldown() is False
    analyzer._cooldown_until = time.monotonic() + 60
    assert analyzer.in_cooldown() is True
    analyzer._cooldown_until = time.monotonic() - 1
    assert analyzer.in_cooldown() is False


def posts_from_views(views, *, reactions=0, comments=0, forwards=0, days_step=1):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    return [
        {
            "views": value,
            "reactions": reactions,
            "forwards": forwards,
            "comments": comments,
            "date": start + timedelta(days=index * days_step),
            "author": None,
        }
        for index, value in enumerate(views)
    ]


def test_stats_on_flat_views_has_low_cv():
    analyzer = make_analyzer()
    posts = posts_from_views([10_000, 10_050, 9_980, 10_020, 10_010, 9_990, 10_030, 10_000])
    stats = analyzer._build_stats(posts, 50_000, "channel")
    assert stats["posts_analyzed"] == 8
    assert stats["cv_percent"] < 1
    assert stats["er_percent"] == 20.02
    signals = _post_signals(
        "channel", stats, subscribers=50_000, reactions_enabled=True, comments_enabled=False
    )
    codes = {signal.code for signal in signals}
    assert "flat_views" in codes


def test_stats_er_calculation():
    analyzer = make_analyzer()
    posts = posts_from_views([1_000] * 10, reactions=5, forwards=2, comments=1)
    stats = analyzer._build_stats(posts, 100_000, "channel")
    assert stats["avg_views"] == 1_000
    assert stats["median_views"] == 1_000
    assert stats["er_percent"] == 1.0
    assert stats["engagement_percent"] == 0.8
    # 10 постов на интервале в 9 дней → 1.11 поста в день
    assert stats["posts_per_day"] == 1.11
    assert stats["views_series"] == [1_000] * 10


def test_missing_views_is_safe():
    analyzer = make_analyzer()
    posts = posts_from_views([None, None])
    stats = analyzer._build_stats(posts, None, "group")
    assert stats["posts_with_views"] == 0
    assert stats["avg_views"] is None
    assert stats["er_percent"] is None


def test_low_reach_flagged_for_channel():
    analyzer = make_analyzer()
    posts = posts_from_views([500, 520, 480, 510, 490, 505, 495, 500], reactions=1)
    stats = analyzer._build_stats(posts, 200_000, "channel")
    signals = _post_signals(
        "channel", stats, subscribers=200_000, reactions_enabled=True, comments_enabled=False
    )
    codes = {signal.code for signal in signals}
    assert "er_dead" in codes


def test_healthy_channel_has_no_high_signals():
    analyzer = make_analyzer()
    views = [7_500, 9_100, 8_300, 12_800, 8_900, 7_100, 18_500, 9_300, 8_100, 9_900]
    posts = posts_from_views(views, reactions=40, forwards=6, comments=12)
    stats = analyzer._build_stats(posts, 30_000, "channel")
    signals = _post_signals(
        "channel", stats, subscribers=30_000, reactions_enabled=True, comments_enabled=True
    )
    assert all(signal.points < 15 for signal in signals)
    risk = _build_risk(signals, confidence="medium")
    assert risk["level"] in {"low", "medium"}


def test_view_spikes_flagged():
    analyzer = make_analyzer()
    views = [5_000, 5_100, 4_900, 5_050, 4_950, 5_200, 60_000, 5_000, 5_100, 4_900]
    posts = posts_from_views(views, reactions=60, forwards=10, comments=8)
    stats = analyzer._build_stats(posts, 20_000, "channel")
    assert stats["outlier_posts"] >= 1
    signals = _post_signals(
        "channel", stats, subscribers=20_000, reactions_enabled=True, comments_enabled=True
    )
    assert "view_spikes" in {signal.code for signal in signals}


def test_zero_reactions_flagged():
    analyzer = make_analyzer()
    posts = posts_from_views([15_000] * 10)
    stats = analyzer._build_stats(posts, 100_000, "channel")
    signals = _post_signals(
        "channel", stats, subscribers=100_000, reactions_enabled=True, comments_enabled=False
    )
    assert "zero_reactions" in {signal.code for signal in signals}


def test_audience_quality_signals():
    quality = {
        "available": True,
        "participants_sampled": 100,
        "no_photo_percent": 82.0,
        "no_photo_count": 82,
        "no_username_percent": 91.0,
        "deleted_percent": 18.0,
        "bots_percent": 12.0,
        "messages_sampled": 50,
        "distinct_authors": 10,
        "author_diversity_percent": 20.0,
    }
    codes = {signal.code for signal in _audience_signals(quality)}
    assert {"no_photo_70", "no_username_80", "deleted_15", "bots_share", "low_author_diversity"} <= codes


def test_risk_levels_and_cap():
    low = _build_risk([], confidence="high")
    assert low["level"] == "low" and low["score"] == 0

    medium = _build_risk([_signal("a", "A", "a", 40, "medium")], confidence="high")
    assert medium["level"] == "medium" and medium["score"] == 40

    high = _build_risk(
        [_signal("a", "A", "a", 50, "high"), _signal("b", "B", "b", 80, "high")],
        confidence="high",
    )
    assert high["level"] == "high" and high["score"] == 100


def test_target_normalization_variants():
    assert normalize_target("@Durov")["value"] == "durov"
    assert normalize_target("https://t.me/telegram?tab=1")["value"] == "telegram"
    assert normalize_target("t.me/+AbCdEf123")["kind"] == "invite"
    assert normalize_target("https://t.me/joinchat/AbCdEf123")["kind"] == "invite"
    assert normalize_target("tg://resolve?domain=durov")["value"] == "durov"


def test_invalid_targets():
    import pytest

    from backend.analyzer import InvalidTargetError

    for bad in ("", "https://example.com/channel", "@a", "not a link"):
        with pytest.raises(InvalidTargetError):
            normalize_target(bad)


# --- capabilities: чаты и каналы считаются по-разному -----------------------


def test_capabilities_channel():
    from backend.analyzer import _capabilities

    caps = _capabilities("channel")
    assert caps["has_subscribers"] is True
    assert caps["has_er"] is True
    assert caps["has_reach"] is True
    assert caps["has_reactions"] is True
    assert caps["subscriber_label"] == "Подписчики"


def test_capabilities_chat():
    from backend.analyzer import _capabilities

    for kind in ("supergroup", "group"):
        caps = _capabilities(kind)
        assert caps["has_subscribers"] is False, kind
        assert caps["has_er"] is False, kind
        assert caps["has_reach"] is False, kind
        assert caps["subscriber_label"] == "Участники", kind


def test_capabilities_unknown_kind_is_safe():
    from backend.analyzer import _capabilities

    caps = _capabilities("something")
    assert caps["has_views"] is False
    assert caps["has_er"] is False


def test_capabilities_returns_copy():
    from backend.analyzer import CAPABILITIES, _capabilities

    caps = _capabilities("channel")
    caps["has_er"] = False
    assert CAPABILITIES["channel"]["has_er"] is True


def test_chat_does_not_get_zero_reactions_signal():
    """В чатах ноль реакций при тысячах просмотров — норма, не сигнал."""
    stats = {"avg_views": 8000, "posts_with_views": 20, "cv_percent": 40.0, "avg_reactions": 0}
    channel = _post_signals("channel", stats, subscribers=10000, reactions_enabled=None, comments_enabled=False)
    chat = _post_signals(
        "supergroup", stats, subscribers=None, reactions_enabled=None, comments_enabled=False, is_chat=True
    )
    assert "zero_reactions" in {item.code for item in channel}
    assert "zero_reactions" not in {item.code for item in chat}


def test_chat_views_are_not_er():
    """Для чатов ER не считается, даже если участников много."""
    analyzer = make_analyzer()
    posts = posts_from_views([5000] * 20)
    channel_stats = analyzer._build_stats(posts, subscribers=10000, kind="channel")
    chat_stats = analyzer._build_stats(posts, subscribers=10000, kind="supergroup")
    assert channel_stats["er_percent"] == 50.0
    assert chat_stats["er_percent"] is None


def test_chat_gets_no_low_reach_signal():
    """Сигнал «низкий охват» относится только к каналам."""
    stats = {"avg_views": 50, "posts_with_views": 20, "cv_percent": 40.0, "er_percent": 0.5}
    chat = _post_signals(
        "supergroup", stats, subscribers=None, reactions_enabled=None, comments_enabled=False, is_chat=True
    )
    chat_codes = {item.code for item in chat}
    assert not {"er_dead", "er_low", "er_spike"} & chat_codes


# --- окно по дате, срезы, зрелые посты -------------------------------------


def posts_with_dates(days_ago_list, views_list=None):
    now = datetime.now(timezone.utc)
    result = []
    for index, days in enumerate(days_ago_list):
        result.append(
            {
                "views": (views_list or [1000] * len(days_ago_list))[index],
                "reactions": 5,
                "forwards": 1,
                "comments": 0,
                "date": now - timedelta(days=days),
                "author": None,
            }
        )
    return result


def test_mature_posts_excludes_recent():
    analyzer = make_analyzer()
    posts = posts_with_dates([1, 3, 7, 10, 30], [500, 600, 1000, 1100, 1200])
    mature = analyzer._mature_posts(posts)
    # Посты 7, 10 и 30 дней назад — зрелые (>= 7 дней).
    assert len(mature) == 3
    assert {post["views"] for post in mature} == {1000, 1100, 1200}


def test_period_slices_split_by_30_days():
    analyzer = make_analyzer()
    posts = posts_with_dates([1, 5, 15, 40, 50, 75, 85, 200], [100, 200, 300, 400, 500, 600, 700, 800])
    period = analyzer._build_period(posts, requested_days=90, reached_limit=False)
    slices = period["slices"]
    assert len(slices) == 3
    assert slices[0]["posts"] == 3  # 1, 5, 15 дней
    assert slices[1]["posts"] == 2  # 40, 50
    assert slices[2]["posts"] == 2  # 75, 85
    # Пост 200 дней назад в окно не попадает: 7 из 8 постов разложены по срезам.
    assert sum(item["posts"] for item in slices) == 7


def test_period_median_uses_mature_only():
    analyzer = make_analyzer()
    # Свежие посты (1–3 дня) с заниженными просмотрами не должны тянуть медиану вниз.
    posts = posts_with_dates([1, 2, 3, 10, 20, 30], [10, 10, 10, 1000, 1100, 1200])
    period = analyzer._build_period(posts, requested_days=90, reached_limit=False)
    assert period["mature_posts"] == 3
    assert period["mature_median_views"] == 1100


def test_period_reports_truncation():
    analyzer = make_analyzer()
    posts = posts_with_dates([i for i in range(1, 50)])
    period = analyzer._build_period(posts, requested_days=90, reached_limit=True)
    assert period["truncated_by_limit"] is True


def test_slice_signal_detects_reach_shelf():
    """Охват обвалился после прошлого месяца — это «полка»."""
    period = {
        "slices": [
            {"posts": 10, "median_views": 200},
            {"posts": 10, "median_views": 1200},
            {"posts": 10, "median_views": 1150},
        ]
    }
    codes = {item.code for item in _slice_signals(period)}
    assert "reach_shelf" in codes


def test_slice_signal_detects_spike():
    period = {
        "slices": [
            {"posts": 10, "median_views": 3000},
            {"posts": 10, "median_views": 800},
            {"posts": 10, "median_views": 750},
        ]
    }
    codes = {item.code for item in _slice_signals(period)}
    assert "reach_spike" in codes


def test_slice_signal_quiet_on_flat_reach():
    period = {
        "slices": [
            {"posts": 10, "median_views": 1000},
            {"posts": 10, "median_views": 1050},
            {"posts": 10, "median_views": 980},
        ]
    }
    assert _slice_signals(period) == []


def test_slice_signal_ignores_small_slices():
    """Срез из 2 постов статистически ничего не значит."""
    period = {
        "slices": [
            {"posts": 2, "median_views": 10},
            {"posts": 10, "median_views": 1000},
            {"posts": 10, "median_views": 1000},
        ]
    }
    assert _slice_signals(period) == []


def test_posts_limit_clamped_to_5000():
    analyzer = TelegramAnalyzer(
        api_id=1, api_hash="0" * 32, session_string="", posts_limit=9999
    )
    assert analyzer.posts_limit == 5000


def test_posts_limit_keeps_high_values():
    analyzer = TelegramAnalyzer(
        api_id=1, api_hash="0" * 32, session_string="", posts_limit=4000
    )
    assert analyzer.posts_limit == 4000


def test_participants_limit_keeps_1000():
    analyzer = TelegramAnalyzer(
        api_id=1, api_hash="0" * 32, session_string="", participants_limit=1000
    )
    assert analyzer.participants_limit == 1000


def test_window_days_clamped():
    analyzer = TelegramAnalyzer(
        api_id=1, api_hash="0" * 32, session_string="", window_days=1
    )
    assert analyzer.window_days == 7


# --- язык аудитории, неактивные подписчики, мониторинг охвата --------------


def test_text_language_ru_en_other():
    assert _text_language("Привет мир") == "ru"
    assert _text_language("Hello world") == "en"
    assert _text_language("12345") is None
    assert _text_language("") is None
    # Смешанный текст: кириллицы больше половины — по преобладанию "ru".
    assert _text_language("привет hello") == "ru"


def test_language_distribution():
    dist = _language_distribution(["Привет", "Hello", "Привет"])
    assert dist == {"ru": 66.7, "en": 33.3}
    assert _language_distribution([]) is None


def test_inactive_subscribers_from_stats():
    analyzer = make_analyzer()
    posts = posts_from_views([1000] * 10)
    stats = analyzer._build_stats(posts, 50_000, "channel")
    assert stats["er_percent"] == 2.0
    assert stats["inactive_subscribers_percent"] == 93.3
    group_stats = analyzer._build_stats(posts, 50_000, "group")
    assert "inactive_subscribers_percent" not in group_stats


def test_inactive_subscribers_clamped_to_zero_for_high_er():
    analyzer = make_analyzer()
    posts = posts_from_views([4000] * 10)
    stats = analyzer._build_stats(posts, 10_000, "channel")
    assert stats["er_percent"] == 40.0
    assert stats["inactive_subscribers_percent"] == 0.0


def test_reach_of_prefers_ad_then_period():
    analyzer = make_analyzer()
    assert analyzer._reach_of({"ad": {"reach_estimate": 100}}) == 100
    assert analyzer._reach_of({"period": {"mature_median_views": 200}}) == 200
    assert analyzer._reach_of({}) is None


# --- сегментный скоринг и новые антифрод-сигналы ---------------------------


def test_tier_boundaries():
    assert _tier(None) == "micro"
    assert _tier(4999) == "micro"
    assert _tier(5000) == "medium"
    assert _tier(50_000) == "medium"
    assert _tier(50_001) == "large"


def test_er_dead_for_micro_channel():
    stats = {"avg_views": 50, "posts_with_views": 10, "cv_percent": 40.0, "er_percent": 5.0}
    signals = _post_signals(
        "channel", stats, subscribers=1000, reactions_enabled=True, comments_enabled=False
    )
    assert "er_dead" in {item.code for item in signals}


def test_er_low_and_spike_for_large_channel():
    low_stats = {"avg_views": 3000, "posts_with_views": 10, "cv_percent": 40.0, "er_percent": 3.0}
    low_signals = _post_signals(
        "channel", low_stats, subscribers=100_000, reactions_enabled=True, comments_enabled=False
    )
    assert "er_low" in {item.code for item in low_signals}

    spike_stats = {
        "avg_views": 35_000,
        "posts_with_views": 10,
        "cv_percent": 40.0,
        "er_percent": 35.0,
    }
    spike_signals = _post_signals(
        "channel", spike_stats, subscribers=100_000, reactions_enabled=True, comments_enabled=False
    )
    assert "er_spike" in {item.code for item in spike_signals}

    # Высокочастотный канал: пороги ниже в 1.5 раза, ER 25% уже подозрителен.
    frequent_stats = dict(spike_stats, er_percent=25.0, posts_per_day=20.0)
    frequent_signals = _post_signals(
        "channel", frequent_stats, subscribers=100_000, reactions_enabled=True, comments_enabled=False
    )
    assert "er_spike" in {item.code for item in frequent_signals}


def test_normal_er_gives_no_er_signals():
    stats = {"avg_views": 10_000, "posts_with_views": 10, "cv_percent": 40.0, "er_percent": 10.0}
    signals = _post_signals(
        "channel", stats, subscribers=100_000, reactions_enabled=True, comments_enabled=False
    )
    assert not {"er_dead", "er_low", "er_spike"} & {item.code for item in signals}


def test_copy_paste_reaction_signal():
    profile = {"👍": 8, "🔥": 2}
    posts = [{"reaction_emojis": dict(profile)} for _ in range(5)]
    assert _copy_paste_reaction_signal(posts) is not None
    assert _copy_paste_reaction_signal(posts[:3]) is None


def test_reach_step_signal():
    now = datetime.now(timezone.utc)
    posts = [
        {"views": 3000, "date": now - timedelta(days=10)}
        for _ in range(5)
    ] + [
        {"views": 1000, "date": now - timedelta(days=20)}
        for _ in range(5)
    ]
    assert _reach_step_signal(posts) is not None


def test_scam_ad_signal():
    posts = [{"text": "Казино онлайн! Переходи и забирай бонус, #реклама"}]
    signal, words = _scam_ad_signal(posts)
    assert signal is not None
    assert "казино" in words


def test_extract_contact():
    assert _extract_contact("По вопросам рекламы: @manager_x", "@channel") == "@manager_x"
    assert _extract_contact("@channel", "@channel") is None
    assert _extract_contact("Привет @other @third", "@channel") is None
