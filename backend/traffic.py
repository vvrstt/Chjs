"""Рекламная загрузка канала: сколько в нём рекламы и что с охватом.

Зачем это закупщику. Медиана просмотров по всем постам обманывает: если
канал наполовину состоит из рекламы, а рекламные посты проседают вдвое,
то покупка там даст именно просевший охват, а не медиану. Руками это
смотрят так: листают канал, находят рекламу, сравнивают просмотры.

Здесь то же самое, но автоматически и без новых запросов к Telegram —
работаем по текстам постов, которые уже собраны.

Как отличаем рекламу (без ML):
  * маркировка по закону о рекламе — «erid», «реклама», «#реклама»;
  * призыв и ссылки — «подписывайся», «переходи», t.me-ссылка в конце поста;
  * коммерческие маркеры — «промокод», «скидка», «заказать», «бесплатно»;
  * контакт рекламодателя — «по вопросам рекламы», @username в подписи.

Важно: канал про маркетинг пишет «реклама» постоянно, поэтому одного
слова мало — нужна комбинация маркеров или явная маркировка (erid).
Порог подобран так, чтобы обычные посты с одним «скидка» не считались
рекламой.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import Any

# Явная маркировка — сразу реклама, без сомнений.
# Голое слово «реклама» сюда НЕ входит: каналы про маркетинг пишут его
# в каждом втором посте и попадали бы в рекламные.
LEGAL_MARKERS = (
    "erid",
    "#реклама",
    "на правах рекламы",
    "рекламный материал",
    "реклама. ",
)

# Коммерческие и призывные маркеры: по одному не решают, в сумме — да.
CTA_MARKERS = (
    "подписывай",
    "подпишись",
    "переходи",
    "перейдите",
    "залетай",
    "жми",
    "успей",
    "только сегодня",
    "промокод",
    "промо ",
    "спецпредложение",
    "заказать",
    "закажи",
    "оставить заявку",
    "бесплатн",
    "скидк",
    "дешевле",
    "выгоднее",
    "консультац",
    "регистрац",
    "инвестируй",
    "заработай",
    "заработок",
)

# Фразы, которыми канал продаёт рекламу у себя.
SALE_MARKERS = (
    "по вопросам рекламы",
    "реклама в канале",
    "заказать рекламу",
    "разместить рекламу",
    "прайс",
    "cpm",
    "охваты",
    "статистика канала",
)

# Подпись с @username в самом конце поста — типичный вид рекламной интеграции.
_SIGNATURE_RE = re.compile(r"(?:^|\n)\s*@[a-zA-Z][a-zA-Z0-9_]{4,31}\s*$")
_TME_LINK_RE = re.compile(r"t\.me/(?:\+|joinchat/)?[a-zA-Z0-9_+]{3,}", re.IGNORECASE)

# Сколько маркеров достаточно для вердикта «реклама».
CTA_SCORE_FOR_AD = 2


@dataclass
class AdMark:
    is_ad: bool
    score: int
    reasons: list[str] = field(default_factory=list)


def detect_ad(text: str | None) -> AdMark:
    """Оценивает один пост. Возвращает вердикт, счёт и причины."""

    raw = (text or "").strip()
    if not raw:
        return AdMark(is_ad=False, score=0)
    lowered = raw.lower()
    reasons: list[str] = []
    score = 0

    for marker in LEGAL_MARKERS:
        if marker in lowered:
            # «Реклама» в описании канала — не то же самое, что в посте,
            # но для поста это сильнейший сигнал.
            score += 3
            reasons.append(f"маркировка «{marker}»")
            break

    cta_hits = [marker for marker in CTA_MARKERS if marker in lowered]
    score += len(cta_hits)
    if cta_hits:
        reasons.append("призыв: " + ", ".join(cta_hits[:3]))

    if _TME_LINK_RE.search(raw):
        score += 1
        reasons.append("ссылка t.me")

    if _SIGNATURE_RE.search(raw):
        score += 1
        reasons.append("подпись @канал в конце")

    for marker in SALE_MARKERS:
        if marker in lowered:
            # Прайс и «по вопросам рекламы» — это про сам канал,
            # а не про сторонний рекламный пост.
            score -= 2
            reasons.append(f"своя продажа мест «{marker}»")
            break

    return AdMark(is_ad=score >= CTA_SCORE_FOR_AD, score=score, reasons=reasons)


def _median(values: list[int | float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def analyze_ad_load(posts: list[dict[str, Any]]) -> dict[str, Any]:
    """Считает рекламную загрузку и просадку охвата на рекламе.

    На вход — посты с полями text, views, date (как их собирает анализатор).
    Учитываем только посты с просмотрами: без них просадку не измерить.
    """

    with_views = [post for post in posts if post.get("views")]

    total_posts = len(posts)
    tagged = 0
    reasons_counter: dict[str, int] = {}
    ad_views: list[int] = []
    organic_views: list[int] = []

    for post in with_views:
        mark = detect_ad(post.get("text"))
        if mark.is_ad:
            tagged += 1
            ad_views.append(int(post["views"]))
            for reason in mark.reasons:
                key = reason.split(":")[0]
                reasons_counter[key] = reasons_counter.get(key, 0) + 1
        else:
            organic_views.append(int(post["views"]))

    organic_median = _median(organic_views)
    ad_median = _median(ad_views)

    # Доля рекламы — от постов с просмотрами: тексты без просмотров
    # всё равно участвуют в знаменателе как «остальные посты».
    sample = len(with_views)
    share = round(tagged / sample * 100, 1) if sample else None

    # Просадка: насколько рекламный охват ниже обычного.
    drop_percent = None
    if organic_median and ad_median is not None:
        drop_percent = round((1 - ad_median / organic_median) * 100, 1)

    # Ожидаемый охват рекламы: если рекламы достаточно для статистики,
    # берём её медиану — именно столько получит новый рекламодатель.
    expected_views = ad_median if ad_median is not None and tagged >= 5 else organic_median

    return {
        "available": sample > 0,
        "sample_posts": sample,
        "ad_posts": tagged,
        "organic_posts": sample - tagged,
        "share_percent": share,
        "level": _load_level(share),
        "organic_median_views": organic_median,
        "ad_median_views": ad_median,
        "drop_percent": drop_percent,
        "expected_views": expected_views,
        "reasons": sorted(reasons_counter.items(), key=lambda item: -item[1])[:4],
        "summary": _summary(share, drop_percent, organic_median, ad_median),
    }


def _load_level(share: float | None) -> str:
    if share is None:
        return "unknown"
    # Порог 35 % — момент, когда канал наполовину живёт с рекламы и
    # аудитория начинает выгорать. 20 % — уже плотно.
    if share >= 35:
        return "high"
    if share >= 20:
        return "medium"
    return "low"


def _summary(
    share: float | None,
    drop: float | None,
    organic: float | None,
    ad: float | None,
) -> str:
    if share is None:
        return "Недостаточно постов с просмотрами, чтобы оценить рекламную загрузку."
    level = _load_level(share)
    head = {
        "low": "Рекламы мало — канал не выглядит рекламной площадкой.",
        "medium": "Умеренная рекламная загрузка.",
        "high": "Канал плотно загружен рекламой: аудитория привыкла, но и устаёт.",
        "unknown": "Оценить загрузку не удалось.",
    }[level]
    bits = [f"Реклама в {share:g}% постов"]
    if drop is not None and ad is not None and organic is not None:
        if drop >= 20:
            bits.append(
                f"рекламный охват ниже обычного на {drop:g}% "
                f"({round(ad)} против {round(organic)}) — закладывайте это в цену"
            )
        elif drop > -10:
            bits.append("реклама держит охват примерно на уровне обычных постов")
        else:
            bits.append("рекламные посты собирают даже больше обычных")
    return f"{head} " + "; ".join(bits) + "."


def merge_into_ad(ad: dict[str, Any] | None, load: dict[str, Any]) -> dict[str, Any] | None:
    """Подмешивает рекламную нагрузку в блок цены и пересчитывает ожидание.

    Цена считается от того охвата, который реально получает рекламодатель,
    а не от общей медианы канала.
    """

    if ad is None:
        return None
    expected = load.get("expected_views")
    if not expected:
        ad["ad_load"] = load
        return ad

    cpm = ad.get("cpm") or {}
    mid = cpm.get("mid")
    if mid:
        price = ad.get("price") or {}
        low, high = cpm.get("low"), cpm.get("high")
        ad["price_from_ads"] = True
        if low and high:
            price["low"] = _round_money(expected * low / 1000)
            price["high"] = _round_money(expected * high / 1000)
        price["mid"] = _round_money(expected * mid / 1000)

    old_reach = ad.get("reach_estimate")
    if old_reach and expected != old_reach:
        ad["reach_all_posts"] = old_reach
        ad["reach_estimate"] = int(expected)

    ctr = ad.get("ctr") or {}
    if ctr.get("percent"):
        clicks = int(round(expected * ctr["percent"] / 100))
        ctr["clicks"] = clicks
        if clicks and mid:
            ctr["cpc"] = round(expected * mid / 1000 / clicks, 1)

    ad["ad_load"] = load
    return ad


def _round_money(value: float) -> int:
    if value >= 10000:
        return int(round(value / 500.0) * 500)
    if value >= 2000:
        return int(round(value / 100.0) * 100)
    return int(round(value / 10.0) * 10)


def build_trend(slices: list[dict[str, Any]]) -> dict[str, Any]:
    """Тренд охвата по 30-дневным срезам: растёт канал или сгорает.

    Берём только срезы с постами и сравниваем свежий с самым старым —
    это устойчивее, чем наклон по трём точкам.
    """

    filled = [
        item
        for item in (slices or [])
        if item.get("posts") and item.get("median_views")
    ]
    if len(filled) < 2:
        return {
            "available": False,
            "direction": "unknown",
            "change_percent": None,
            "label": "Недостаточно срезов для тренда",
        }

    # slices идут от свежих к старым: [0] — последние 30 дней.
    newest = filled[0]["median_views"]
    oldest = filled[-1]["median_views"]
    if not oldest:
        return {
            "available": False,
            "direction": "unknown",
            "change_percent": None,
            "label": "Недостаточно данных",
        }

    change = round((newest - oldest) / oldest * 100, 1)
    if change <= -15:
        direction = "falling"
        label = f"Охват падает: −{abs(change):g}% за {len(filled) * 30} дней"
    elif change >= 15:
        direction = "growing"
        label = f"Охват растёт: +{change:g}% за {len(filled) * 30} дней"
    else:
        direction = "flat"
        label = f"Охват стабилен: {change:+g}% за {len(filled) * 30} дней"

    return {
        "available": True,
        "direction": direction,
        "change_percent": change,
        "newest_median": newest,
        "oldest_median": oldest,
        "slices_compared": len(filled),
        "label": label,
    }


# CPC ниши. Закупщик мыслит не только CPM: итоговая стоимость перехода
# считается как CPM / 1000 × (100 / CTR). При CPM крипты ~2380 ₽ и
# CTR 2 % это ≈ 119 ₽ за переход; в дорогих B2B-нишах цена доходит до 200 ₽.
# Ориентир — эвристика от тех же рыночных обзоров, что и CPM; при
# накоплении реальных закупок таблицу стоит заменить на свои данные.
CPC_BENCHMARK_RUB: dict[str, float] = {
    "humor": 45,
    "trash": 55,
    "music": 60,
    "games": 70,
    "art": 80,
    "books": 85,
    "news": 90,
    "news_region": 95,
    "food": 85,
    "quotes": 75,
    "kids": 100,
    "psychology": 110,
    "travel": 105,
    "fitness": 100,
    "auto": 120,
    "lifestyle": 125,
    "beauty": 130,
    "health": 140,
    "design": 150,
    "education": 155,
    "science": 145,
    "it": 160,
    "career": 150,
    "culture": 120,
    "finance": 175,
    "business": 185,
    "crypto": 165,
    "invest": 180,
    "marketing": 190,
    "realty": 200,
    "law": 210,
    "betting": 70,
    "esoteric": 65,
    "animals": 70,
}
DEFAULT_CPC = 120.0


def cpc_benchmark(theme_code: str | None, cpm_mid: float | None, ctr_percent: float | None) -> dict[str, Any]:
    """Сравнивает цену перехода канала с ориентиром по нише.

    Возвращает расчётный CPC канала (по его CPM и CTR), рыночный ориентир
    для ниши и отклонение в процентах: минус — дешевле рынка.
    """

    if not cpm_mid or not ctr_percent:
        return {"available": False}

    cpc = round(cpm_mid / 1000 * (100 / ctr_percent), 1)
    benchmark = CPC_BENCHMARK_RUB.get(theme_code or "", DEFAULT_CPC)
    delta = round((cpc - benchmark) / benchmark * 100, 1)

    if delta <= -15:
        verdict = "дешевле рынка"
        tone = "ok"
    elif delta < 15:
        verdict = "в рынке"
        tone = "neutral"
    else:
        verdict = "дороже рынка"
        tone = "bad"

    return {
        "available": True,
        "cpc": cpc,
        "benchmark": benchmark,
        "delta_percent": delta,
        "verdict": verdict,
        "tone": tone,
        "theme_code": theme_code,
    }
