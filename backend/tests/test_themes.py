"""Тесты классификатора тематик и рекламной оценки."""

import os

from backend.analyzer import TelegramAnalyzer
from backend.themes import (
    BASE_CPM_RUB,
    CATEGORIES,
    STEMS,
    classify,
    cpm_range,
)


def make_analyzer() -> TelegramAnalyzer:
    return TelegramAnalyzer(
        api_id=int(os.getenv("API_ID", "1")),
        api_hash=os.getenv("API_HASH", "0" * 32),
        session_string=os.getenv("TELETHON_SESSION", ""),
    )


def test_taxonomy_has_27_categories():
    assert len(CATEGORIES) == 27
    codes = [item["code"] for item in CATEGORIES]
    assert len(set(codes)) == 27


def test_every_category_has_stems():
    for item in CATEGORIES:
        assert STEMS.get(item["code"]), item["code"]


def test_market_order_trash_cheaper_than_news_cheaper_than_crypto():
    by_code = {item["code"]: item["cpm"] for item in CATEGORIES}
    assert by_code["trash"] < by_code["humor"]
    # Региональные новости дешевле федеральных: локальная аудитория платит меньше.
    assert by_code["news_region"] < by_code["news"] < by_code["it"]
    assert by_code["it"] < by_code["business"] < by_code["crypto"]
    assert by_code["crypto"] < by_code["realty"]


def test_classify_crypto_channel():
    result = classify(
        title="Крипта и трейдинг",
        description="Сигналы по BTC, обзоры альткоинов",
        texts=["Биткоин обновил максимум", "Трейдинг на споте"],
    )
    assert result.code == "crypto"
    assert result.label == "Крипта / трейдинг"
    assert result.confidence > 0.5


def test_classify_humor_is_cheap():
    result = classify(
        title="Мемы и юмор",
        description="Лучшие мемы каждый день",
        texts=["Смешные коты", "Прикол дня"],
    )
    assert result.code == "humor"
    assert result.cpm_multiplier <= 0.5


def test_classify_realty_is_expensive():
    result = classify(
        title="Недвижимость",
        description="Новостройки и ипотека",
        texts=["Квартиры в новостройках", "Ипотека под 6%"],
    )
    assert result.code == "realty"
    assert result.cpm_multiplier >= 3.0


def test_classify_unknown_channel_returns_no_label():
    result = classify(title="", description="", texts=["Сегодня хорошая погода", "Купил хлеб"])
    assert result.code is None
    assert result.label is None
    assert result.cpm_multiplier == 1.0


def test_classify_empty_input_is_safe():
    result = classify()
    assert result.code is None
    assert result.total_posts == 0


def test_description_weighs_more_than_post():
    """Описание прямо говорит, о чём канал — оно должно перевешивать один пост."""
    result = classify(
        title="Канал про криптовалюты",
        description="Биткоин, эфир, трейдинг, блокчейн",
        texts=["Сегодня отличная погода"],
    )
    assert result.code == "crypto"


def test_stop_words_prevent_false_positives():
    """Слово «суд» не должно тянуть любой текст в юриспруденцию."""
    result = classify(title="Просто канал", description="", texts=["судьба человека", "судьба"])
    assert result.code != "law"


def test_cpm_range_crypto_above_median():
    crypto = cpm_range(2.8)
    median = cpm_range(1.0)
    assert crypto["mid"] > median["mid"]
    assert crypto["low"] < crypto["mid"] < crypto["high"]


def test_base_cpm_reference():
    assert BASE_CPM_RUB == 700
    assert cpm_range(1.0)["mid"] == 700


def test_build_theme_uses_posts_and_description():
    analyzer = make_analyzer()
    entity = {"title": "Крипто-сигналы", "description": "Трейдинг и биткоин"}
    posts = [{"text": "Биткоин вырос"}, {"text": "Альткоины падают"}]
    theme = analyzer._build_theme(entity, posts)
    assert theme["code"] == "crypto"
    assert theme["cpm"]["mid"] > 1000
    assert theme["total_posts"] == 2


def test_build_ad_price_from_mature_reach():
    analyzer = make_analyzer()
    theme = {"code": "crypto", "label": "Крипта / трейдинг", "cpm": {"low": 1270, "mid": 1960, "high": 2650}}
    period = {"mature_median_views": 10000, "mature_avg_views": 11000}
    ad = analyzer._build_ad(theme=theme, period=period, subscribers=100000)
    assert ad is not None
    assert ad["reach_estimate"] == 10000
    # 10 000 × 1960 / 1000 = 19 600 ₽
    assert ad["price"]["mid"] == 19500 or ad["price"]["mid"] == 20000
    assert ad["price"]["low"] < ad["price"]["mid"] < ad["price"]["high"]
    assert ad["cpm"]["mid"] == 1960
    assert "Просмотры ≠ уникальные люди" in ad["disclaimer"]


def test_build_ad_returns_none_without_reach():
    analyzer = make_analyzer()
    assert analyzer._build_ad(theme={"cpm": {"mid": 700}}, period=None, subscribers=None) is None
    assert analyzer._build_ad(theme={"cpm": {"mid": 700}}, period={}, subscribers=None) is None


def test_build_ad_cheap_theme_cheaper_price():
    analyzer = make_analyzer()
    period = {"mature_median_views": 10000}
    cheap = analyzer._build_ad(theme={"cpm": {"low": 200, "mid": 320, "high": 430}}, period=period, subscribers=None)
    pricey = analyzer._build_ad(theme={"cpm": {"low": 1270, "mid": 1960, "high": 2650}}, period=period, subscribers=None)
    assert pricey["price"]["mid"] > cheap["price"]["mid"] * 3
