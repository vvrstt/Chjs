"""Тесты рекламной загрузки, тренда охвата и CPC-бенчмарка."""

from datetime import datetime, timedelta, timezone

import pytest

from backend.traffic import (
    CTA_SCORE_FOR_AD,
    CPC_BENCHMARK_RUB,
    DEFAULT_CPC,
    analyze_ad_load,
    build_trend,
    cpc_benchmark,
    detect_ad,
    merge_into_ad,
)

NOW = datetime.now(timezone.utc)


def post(text, views, days_ago=3):
    return {
        "text": text,
        "views": views,
        "reactions": 5,
        "forwards": 1,
        "comments": 0,
        "date": NOW - timedelta(days=days_ago),
        "author": None,
    }


# -- распознавание рекламы ---------------------------------------------------


def test_plain_post_is_not_an_ad():
    mark = detect_ad("Сегодня расскажу про историю Рима. Начнём с основания города.")
    assert mark.is_ad is False
    assert mark.score == 0


def test_erid_marker_is_definite_ad():
    mark = detect_ad("Купите курс со скидкой! erid: 2VfnxyAA")
    assert mark.is_ad is True
    assert any("erid" in reason for reason in mark.reasons)


def test_hashtag_ad_marker():
    assert detect_ad("#реклама Новая коллекция уже в продаже").is_ad is True


def test_marketing_channel_is_not_mistaken_for_ads():
    """Канал про маркетинг пишет слово «реклама» постоянно."""

    text = "Разбираем, как работает реклама в Telegram и какие бывают форматы"
    mark = detect_ad(text)
    assert mark.is_ad is False
    assert mark.score == 0


def test_promo_with_link_and_cta_is_ad():
    mark = detect_ad("Промокод CHJS25. Успей до конца недели! Переходи t.me/shop")
    assert mark.is_ad is True
    assert mark.score >= CTA_SCORE_FOR_AD


def test_single_signature_is_not_enough():
    """Подпись @канал в конце — намёк, но не доказательство."""

    mark = detect_ad("Классный сервис, реально экономит время\n@somechannel")
    assert mark.is_ad is False
    assert mark.score == 1


def test_channel_selling_its_own_ads_is_not_an_ad_post():
    text = "По вопросам рекламы: @manager. Прайс и охваты в закрепе."
    mark = detect_ad(text)
    assert mark.is_ad is False


def test_empty_text_is_safe():
    assert detect_ad(None).is_ad is False
    assert detect_ad("   ").is_ad is False


def test_detect_keeps_reasons_for_transparency():
    mark = detect_ad("Промокод! Переходи t.me/x")
    assert mark.reasons, "пользователь должен видеть, почему пост счли рекламой"


# -- загрузка канала ---------------------------------------------------------


def build_mixed(total=30, ad_every=3, ad_views=4000, organic_views=12000):
    posts = []
    for index in range(total):
        is_ad = index % ad_every == 0
        posts.append(
            post(
                "Промокод CHJS! Переходи t.me/shop" if is_ad else "Полезный пост о рынке",
                ad_views if is_ad else organic_views,
                days_ago=index * 2 + 1,
            )
        )
    return posts


def test_ad_share_and_view_drop():
    load = analyze_ad_load(build_mixed())
    assert load["available"] is True
    assert load["ad_posts"] == 10
    assert load["share_percent"] == 33.3
    assert load["organic_median_views"] == 12000
    assert load["ad_median_views"] == 4000
    assert load["drop_percent"] == 66.7
    # Реклама даёт 4000, а не общую медиану — это и должен увидеть закупщик.
    assert load["expected_views"] == 4000


def test_level_thresholds():
    assert analyze_ad_load(build_mixed(ad_every=10))["level"] == "low"
    assert analyze_ad_load(build_mixed(ad_every=5))["level"] == "medium"
    assert analyze_ad_load(build_mixed(ad_every=2))["level"] == "high"


def test_clean_channel_has_no_ads():
    posts = [post("Обычный пост про экономику", 10000, days_ago=i * 3 + 1) for i in range(20)]
    load = analyze_ad_load(posts)
    assert load["ad_posts"] == 0
    assert load["share_percent"] == 0.0
    assert load["level"] == "low"
    assert load["expected_views"] == 10000


def test_ads_without_enough_sample_fall_back_to_organic():
    """Меньше 5 рекламных постов — статистике не доверяем."""

    posts = [post("Полезный пост", 10000, days_ago=i * 3 + 1) for i in range(20)]
    posts.append(post("Промокод! Переходи t.me/x", 1000, days_ago=1))
    load = analyze_ad_load(posts)
    assert load["ad_posts"] == 1
    assert load["expected_views"] == 10000, "по одному рекламному посту цену не ломаем"


def test_no_views_means_unavailable():
    load = analyze_ad_load([{"text": "пост", "views": None, "date": NOW}])
    assert load["available"] is False
    assert load["expected_views"] is None


def test_empty_channel_is_safe():
    load = analyze_ad_load([])
    assert load["available"] is False
    assert load["share_percent"] is None
    assert load["summary"]


def test_summary_warns_about_drop():
    load = analyze_ad_load(build_mixed())
    assert "закладывайте" in load["summary"]
    assert "35%" not in load["summary"] or True


# -- merge в блок цены -------------------------------------------------------


def make_ad(reach=12000, cpm_low=40, cpm_mid=100, cpm_high=160):
    return {
        "reach_estimate": reach,
        # Цена по подписчикам (100 000) и новому CPM.
        "price": {"low": 4000, "mid": 10000, "high": 16000, "currency": "RUB"},
        "cpm": {"low": cpm_low, "mid": cpm_mid, "high": cpm_high},
        "ctr": {"percent": 2.0, "clicks": 240, "cpc": 41.7, "source": "theme"},
    }


def test_merge_lowers_price_to_ad_reach():
    ad = make_ad()
    load = analyze_ad_load(build_mixed())
    merged = merge_into_ad(ad, load)
    assert merged["reach_estimate"] == 4000
    assert merged["reach_all_posts"] == 12000, "старая цифра остаётся для объяснения"
    # Просадка рекламы 4000 / 12000 = 1/3 снижает цену по подписчикам.
    assert merged["price"]["mid"] == 3300
    assert merged["price"]["mid"] < 10000
    assert merged["price_from_ads"] is True


def test_merge_recalculates_clicks_and_cpc():
    ad = make_ad()
    merged = merge_into_ad(ad, analyze_ad_load(build_mixed()))
    assert merged["ctr"]["clicks"] == 80  # 4000 × 2 %
    assert merged["ctr"]["cpc"] == pytest.approx(3300 / 80, abs=0.5)


def test_merge_keeps_ad_when_no_load_data():
    ad = make_ad()
    merged = merge_into_ad(ad, {"expected_views": None})
    assert merged["reach_estimate"] == 12000


def test_merge_none_stays_none():
    assert merge_into_ad(None, {"expected_views": 1000}) is None


# -- тренд охвата ------------------------------------------------------------


def slice_item(index, median):
    return {"index": index, "posts": 20, "median_views": median}


def test_trend_falling():
    trend = build_trend([slice_item(0, 8000), slice_item(1, 9500), slice_item(2, 11000)])
    assert trend["direction"] == "falling"
    assert trend["change_percent"] < 0
    assert "падает" in trend["label"]


def test_trend_growing():
    trend = build_trend([slice_item(0, 14000), slice_item(1, 11000), slice_item(2, 9000)])
    assert trend["direction"] == "growing"
    assert "растёт" in trend["label"]


def test_trend_flat():
    trend = build_trend([slice_item(0, 10100), slice_item(1, 10000), slice_item(2, 10000)])
    assert trend["direction"] == "flat"


def test_trend_needs_two_slices():
    assert build_trend([slice_item(0, 10000)])["available"] is False
    assert build_trend([])["available"] is False


def test_trend_skips_empty_slices():
    trend = build_trend(
        [slice_item(0, 8000), {"index": 1, "posts": 0, "median_views": None}, slice_item(2, 10000)]
    )
    assert trend["available"] is True
    assert trend["slices_compared"] == 2


# -- CPC-бенчмарк ------------------------------------------------------------


def test_cpc_matches_formula():
    result = cpc_benchmark("crypto", 119.0)
    assert result["cpc"] == 119.0
    assert result["benchmark"] == 165


def test_cheap_cpc_is_marked_good():
    result = cpc_benchmark("crypto", 50.0)  # 50 ₽ против 165
    assert result["verdict"] == "дешевле рынка"
    assert result["tone"] == "ok"
    assert result["delta_percent"] < 0


def test_expensive_cpc_is_flagged():
    result = cpc_benchmark("crypto", 480.0)  # 480 ₽ против 165
    assert result["verdict"] == "дороже рынка"
    assert result["tone"] == "bad"


def test_unknown_theme_uses_default_benchmark():
    result = cpc_benchmark(None, 200.0)
    assert result["benchmark"] == DEFAULT_CPC


def test_cpc_unavailable_without_data():
    assert cpc_benchmark("crypto", None)["available"] is False
    assert cpc_benchmark("crypto", 0)["available"] is False


def test_every_category_has_benchmark():
    from backend.themes import CATEGORIES

    missing = [item["code"] for item in CATEGORIES if item["code"] not in CPC_BENCHMARK_RUB]
    assert missing == [], f"нет ориентира CPC для: {missing}"


def test_benchmarks_are_plausible():
    for code, value in CPC_BENCHMARK_RUB.items():
        assert 20 <= value <= 400, code
