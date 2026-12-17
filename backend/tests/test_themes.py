"""Тесты классификатора тематик и рекламной оценки."""

import os

from backend.analyzer import TelegramAnalyzer
from backend.themes import (
    CATEGORIES,
    STEMS,
    MARKET_DISCOUNT,
    apply_market_discount,
    auto_ctr,
    classify,
    cpm_mid,
    cpm_range,
)


def make_analyzer() -> TelegramAnalyzer:
    return TelegramAnalyzer(
        api_id=int(os.getenv("API_ID", "1")),
        api_hash=os.getenv("API_HASH", "0" * 32),
        session_string=os.getenv("TELETHON_SESSION", ""),
    )


def test_taxonomy_has_market_categories():
    # 30 ниш из справочника цен + 4 служебные (ставки, эзотерика,
    # животные, трэш), которых в справочнике нет.
    assert len(CATEGORIES) == 34
    codes = [item["code"] for item in CATEGORIES]
    assert len(set(codes)) == 34
    for item in CATEGORIES:
        assert 0 < item["low"] < item["high"], item["code"]


def test_no_extra_market_discount():
    """Цены уже рыночные (TeleTarget), доп. скидка не применяется — только округление до десятков."""

    for item in CATEGORIES:
        assert apply_market_discount(item["high"]) == round(item["high"] / 10) * 10
        assert apply_market_discount(item["low"]) == round(item["low"] / 10) * 10
    assert MARKET_DISCOUNT == 1.0


def test_every_category_has_stems():
    for item in CATEGORIES:
        assert STEMS.get(item["code"]), item["code"]


def test_market_order_trash_cheaper_than_news_cheaper_than_crypto():
    by_code = {item["code"]: cpm_mid(item) for item in CATEGORIES}
    # Музыка — самая дешёвая ниша по подписчикам (TeleTarget). Трэш/18+
    # дешевле среднего, но не «самый дешёвый».
    assert by_code["music"] == min(by_code.values())
    assert by_code["trash"] < by_code["news"]
    assert by_code["humor"] < by_code["news"] < by_code["it"]
    assert by_code["it"] < by_code["business"]
    assert by_code["crypto"] < by_code["invest"] < by_code["realty"] < by_code["law"]


def test_price_list_bounds_are_sane():
    """Каждый диапазон — из справочника: low < high, порядок величин реальный."""
    for item in CATEGORIES:
        assert 5 <= item["low"] < item["high"] <= 400, item["code"]
        assert (item["high"] - item["low"]) / item["high"] < 0.85, item["code"]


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
    assert result.cpm_high <= 50  # дешёвая ниша: 45 ₽ за 1000 подписчиков


def test_classify_realty_is_expensive():
    result = classify(
        title="Недвижимость",
        description="Новостройки и ипотека",
        texts=["Квартиры в новостройках", "Ипотека под 6%"],
    )
    assert result.code == "realty"
    assert result.cpm_low >= 150  # 150 ₽ за 1000 подписчиков
    assert result.cpm_mid >= 250  # (150 + 350) / 2


def test_classify_unknown_channel_returns_no_label():
    result = classify(title="", description="", texts=["Сегодня хорошая погода", "Купил хлеб"])
    assert result.code is None
    assert result.label is None
    # Совсем нет сигналов — пустой диапазон; диапазон по умолчанию
    # подставляет анализатор через cpm_range(None).
    assert result.cpm_low == 0
    assert cpm_range(None)["mid"] > 0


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
    crypto = cpm_range("crypto")
    median = cpm_range(None)
    assert crypto["mid"] > median["mid"]
    assert crypto["low"] < crypto["mid"] < crypto["high"]


def test_cpm_range_matches_price_list():
    """Диапазоны — рыночные цены TeleTarget без доп. скидки."""
    crypto = cpm_range("crypto")
    assert crypto["low"] == 40
    assert crypto["mid"] == 100
    assert crypto["high"] == 160
    law = cpm_range("law")
    assert law["low"] == 170
    assert law["mid"] == 285  # (170 + 400) / 2
    assert law["high"] == 400


def test_auto_ctr_follows_niche_demand():
    assert auto_ctr("максимальный")["percent"] > auto_ctr("средний")["percent"]
    assert auto_ctr("средний")["percent"] > auto_ctr("низкий")["percent"]
    assert auto_ctr(None)["percent"] == 1.2
    low = auto_ctr("низкий")
    assert 0.5 <= low["percent"] <= 3.0
    assert low["source"] == "theme"


def test_build_theme_uses_posts_and_description():
    analyzer = make_analyzer()
    entity = {"title": "Крипто-сигналы", "description": "Трейдинг и биткоин"}
    posts = [{"text": "Биткоин вырос"}, {"text": "Альткоины падают"}]
    theme = analyzer._build_theme(entity, posts)
    assert theme["code"] == "crypto"
    assert theme["cpm"]["mid"] == cpm_range("crypto")["mid"]
    assert theme["total_posts"] == 2


def test_build_ad_price_from_subscribers():
    analyzer = make_analyzer()
    theme = {"code": "crypto", "label": "Крипта / трейдинг", "cpm": {"low": 40, "mid": 100, "high": 160}}
    period = {"mature_median_views": 10000, "mature_avg_views": 11000}
    ad = analyzer._build_ad(theme=theme, period=period, subscribers=100000)
    assert ad is not None
    assert ad["reach_estimate"] == 10000
    # 100 000 × 100 / 1000 = 10 000 ₽
    assert ad["price"]["low"] == 4000
    assert ad["price"]["mid"] == 10000
    assert ad["price"]["high"] == 16000
    assert ad["cpm"]["mid"] == 100
    assert ad["price_per_1000_subscribers"] == 100
    assert "Просмотры ≠ уникальные люди" in ad["disclaimer"]


def test_build_ad_returns_none_without_reach_or_subscribers():
    analyzer = make_analyzer()
    assert analyzer._build_ad(theme={"cpm": {"mid": 100}}, period=None, subscribers=100000) is None
    assert analyzer._build_ad(theme={"cpm": {"mid": 100}}, period={}, subscribers=100000) is None
    assert analyzer._build_ad(theme={"cpm": {"mid": 100}}, period={"mature_median_views": 10000}, subscribers=None) is None


def test_build_ad_cheap_theme_cheaper_price():
    analyzer = make_analyzer()
    period = {"mature_median_views": 10000}
    cheap = analyzer._build_ad(theme={"cpm": {"low": 10, "mid": 20, "high": 45}}, period=period, subscribers=100000)
    pricey = analyzer._build_ad(theme={"cpm": {"low": 120, "mid": 200, "high": 280}}, period=period, subscribers=100000)
    assert pricey["price"]["mid"] > cheap["price"]["mid"] * 3
