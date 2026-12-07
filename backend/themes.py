"""Определение тематики Telegram-канала по тексту постов и описанию.

Зачем: цена рекламы сильно зависит от ниши. Пост в канале про недвижимость
стоит в разы дороже поста в мемном паблике при том же охвате. Без тематики
CPM-оценка получается «средней по больнице».

Как работает (без ML и внешних зависимостей — только stdlib):
  * у каждой из 27 категорий есть набор стемов и весов;
  * описание канала и его название весят больше, чем отдельный пост
    (там обычно прямо написано, о чём канал);
  * каждый пост даёт вклад не больше потолка, чтобы один рекламный
    «простыня-пост» не перетянул весь канал в свою категорию;
  * уверенность = доля постов, где вообще нашлись совпадения, плюс отрыв
    лидера от второго места.

Если совпадений мало, честно возвращаем «не определено» и медианный
коэффициент — выдумывать тематику и цену хуже, чем признать незнание.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# CPM по нишам — реальные рыночные диапазоны из присланного справочника
# «Цены на рекламу» (30 категорий). Храним явные low/high в рублях за
# 1000 просмотров, а не коэффициент: диапазоны из документа не
# пропорциональны — у дешёвых ниш разброс 3x, у дорогих 2x.
#
# ВАЖНО: справочник даёт «прайс админов» — цены, которые каналы просят
# в биржах и каталогах. Реальные закрытые сделки обычно дешевле, поэтому
# ВСЮ вилку опускаем на 30% (MARKET_DISCOUNT): и низ, и верх.
MARKET_DISCOUNT = 0.7

CATEGORIES: list[dict[str, Any]] = [
    {"code": "humor", "label": "Юмор / мемы", "low": 150, "high": 450, "demand": "низкий"},
    {"code": "music", "label": "Музыка / кино", "low": 250, "high": 600, "demand": "низкий"},
    {"code": "games", "label": "Игры / киберспорт", "low": 300, "high": 750, "demand": "средний"},
    {"code": "art", "label": "Искусство / дизайн", "low": 350, "high": 900, "demand": "низкий"},
    {"code": "books", "label": "Книги / литература", "low": 400, "high": 950, "demand": "средний"},
    {"code": "news", "label": "Новости федеральные", "low": 350, "high": 850, "demand": "высокий"},
    {"code": "news_region", "label": "Новости региональные", "low": 450, "high": 1100, "demand": "высокий"},
    {"code": "food", "label": "Еда / кулинария", "low": 450, "high": 1000, "demand": "средний"},
    {"code": "quotes", "label": "Цитаты / мотивация", "low": 500, "high": 1100, "demand": "средний"},
    {"code": "kids", "label": "Дети / родители", "low": 550, "high": 1300, "demand": "высокий"},
    {"code": "psychology", "label": "Психология / саморазвитие", "low": 600, "high": 1400, "demand": "высокий"},
    {"code": "travel", "label": "Путешествия / туризм", "low": 650, "high": 1500, "demand": "средний"},
    {"code": "fitness", "label": "Фитнес / спорт", "low": 600, "high": 1500, "demand": "средний"},
    {"code": "auto", "label": "Авто / мото", "low": 600, "high": 1600, "demand": "высокий"},
    {"code": "lifestyle", "label": "Мода / стиль", "low": 750, "high": 1700, "demand": "высокий"},
    {"code": "beauty", "label": "Красота / уход", "low": 700, "high": 1800, "demand": "высокий"},
    {"code": "health", "label": "Здоровье / медицина", "low": 800, "high": 2000, "demand": "высокий"},
    {"code": "design", "label": "Дизайн / интерьер / ремонт", "low": 900, "high": 2200, "demand": "высокий"},
    {"code": "education", "label": "Образование / курсы", "low": 1000, "high": 2500, "demand": "очень высокий"},
    {"code": "science", "label": "Наука / технологии", "low": 1100, "high": 2600, "demand": "высокий"},
    {"code": "it", "label": "IT / нейросети", "low": 1300, "high": 3000, "demand": "очень высокий"},
    {"code": "career", "label": "Карьера / вакансии / HR", "low": 1200, "high": 2800, "demand": "высокий"},
    {"code": "culture", "label": "Культура / события", "low": 1500, "high": 3200, "demand": "средний"},
    {"code": "finance", "label": "Экономика / финансы", "low": 1500, "high": 3800, "demand": "очень высокий"},
    {"code": "business", "label": "Бизнес / стартапы", "low": 1800, "high": 4500, "demand": "очень высокий"},
    {"code": "crypto", "label": "Крипта / трейдинг", "low": 2000, "high": 4800, "demand": "очень высокий"},
    {"code": "invest", "label": "Инвестиции / фондовый рынок", "low": 2500, "high": 5500, "demand": "максимальный"},
    {"code": "marketing", "label": "Маркетинг / реклама / PR", "low": 3000, "high": 6500, "demand": "максимальный"},
    {"code": "realty", "label": "Недвижимость / строительство", "low": 3500, "high": 7500, "demand": "максимальный"},
    {"code": "law", "label": "Юриспруденция / налоги", "low": 4000, "high": 8500, "demand": "максимальный"},
    # Категории ниже в справочнике отсутствуют, но классификатору нужны:
    # это реальные ниши Telegram, для них берём соседние по рынку диапазоны.
    {"code": "betting", "label": "Ставки / казино", "low": 300, "high": 900, "demand": "средний"},
    {"code": "esoteric", "label": "Эзотерика / гороскопы", "low": 350, "high": 950, "demand": "средний"},
    {"code": "animals", "label": "Животные", "low": 400, "high": 1100, "demand": "средний"},
    {"code": "trash", "label": "18+ / трэш / шок", "low": 200, "high": 600, "demand": "низкий"},
]


def cpm_mid(item: dict[str, Any]) -> int:
    """Середина диапазона — по ней считается «цена в рынке»."""

    return int(round((item["low"] + item["high"]) / 2))


# Старые имена, которые использовал анализатор до перехода на диапазоны.
# Оставляем их, чтобы не ломать импорт и внешние вызовы.
BASE_CPM_RUB = 700

CPM_SPREAD = 0.35  # вилка ±35% вокруг базовой цены категории

# Стемы ищутся как подстроки, поэтому пишем основы, а не полные слова.
# Регистр снимается, «ё» приводится к «е».
STEMS: dict[str, list[str]] = {
    "humor": ["мем", "юмор", "шутк", "смешн", "прикол", "анекдот", "ржач", "смех", "лол", "кек", "развлеч"],
    "music": ["музык", "песн", "концерт", "альбом", "трек", "плейлист", "подкаст", "исполнител", "саундтрек"],
    "games": ["игр", "гейм", "steam", "плейстейшн", "playstation", "xbox", "киберспорт", "стрим", "геймплей", "dota", "cs2", "аниме", "сериал", "фильм", "кино"],
    "art": ["искусств", "художник", "картин", "иллюстр", "архитектур", "творчеств", "фотограф", "выставк"],
    "books": ["книг", "литератур", "роман", "чтен", "библиотек", "поэзи", "проза", "автор"],
    "news": ["новост", "срочн", "сообща", "источник", "пресс-служб", "произошл", "заявлен", "минобр", "кремл", "госдум", "сводк", "сми"],
    "news_region": ["регион", "город", "област", "район", "местн", "мэр", "губернатор", "жкх", "администрац"],
    "food": ["ед", "кулинар", "рецепт", "готов", "блюд", "кафе", "ресторан", "продукт", "выпечк", "десерт", "повар", "меню"],
    "quotes": ["цитат", "высказыван", "афоризм", "мотиватор", "вдохнов", "мудрост", "совет дня", "саморазв"],
    "kids": ["дет", "ребен", "малыш", "школьник", "родител", "мам", "пап", "воспитан", "подгузник", "игрушк", "садик", "материнств"],
    "psychology": ["психолог", "психик", "осознанн", "медитац", "депресс", "тревог", "отношен", "личностн", "привычк", "терап"],
    "travel": ["путешеств", "туризм", "отел", "авиабилет", "виз", "страны", "отдых", "курорт", "поездк", "экскурси"],
    "fitness": ["фитнес", "трениров", "спорт", "качалк", "мышц", "похуден", "марафон", "йог", "упражнен", "кроссфит"],
    "auto": ["авто", "машин", "автомоб", "двигател", "шин", "бензин", "водител", "дтп", "техосмотр", "пробег", "электромоб", "мото"],
    "lifestyle": ["мод", "стил", "одежд", "шопинг", "тренд", "гардероб", "бренд одежд"],
    "beauty": ["красот", "уход", "космет", "бьюти", "макияж", "кож", "маск", "парфюм", "салон"],
    "health": ["здоров", "медиц", "врач", "болезн", "симптом", "лечен", "препарат", "клиник", "диагноз", "витамин", "иммун"],
    "design": ["дизайн", "интерьер", "ремонт", "мебел", "планировк", "декор", "строительств", "отделк"],
    "education": ["обучен", "курс", "урок", "экзамен", "егэ", "образован", "школ", "универ", "студент", "лекци", "репетит", "вебинар"],
    "science": ["наук", "исследован", "открыти", "физик", "хими", "космос", "биолог", "теори", "эксперимент"],
    "it": ["программ", "разработ", "айти", "it ", "код", "python", "javascript", "нейросет", "искусственн", "алгоритм", "сервер", "github", "devops"],
    "career": ["карьер", "ваканси", "работ", "резюме", "собеседован", "hr ", "зарплат", "найм", "фриланс"],
    "culture": ["культур", "театр", "музей", "выставк", "событи", "афиш", "спектакл", "фестивал"],
    "finance": ["эконом", "финанс", "бюджет", "налоги", "ввп", "инфляц", "банк", "рубл", "доллар", "курс"],
    "business": ["бизнес", "предприним", "стартап", "компан", "прибыл", "выручк", "франшиз", "b2b", "маржин", "масштаб"],
    "crypto": ["крипт", "биткоин", "bitcoin", "btc", "ethereum", "эфир", "токен", "блокчейн", "альткоин", "дефи", "defi", "майнинг", "web3", "трейд"],
    "invest": ["инвест", "акци", "фондов", "брокер", "дивиденд", "портфел", "облигац", "биржа", "капитал"],
    "marketing": ["маркетинг", "реклам", "smm", "таргет", "продвиж", "копирайт", "воронк", "pr ", "трафик", "лидогенер"],
    "realty": ["недвиж", "квартир", "ипотек", "новостро", "застрой", "аренд", "риэлт", "жк ", "метраж", "строительств"],
    "law": ["юрист", "юриспруд", "закон", "адвокат", "суд", "штраф", "договор", "нотариу", "госуслуг", "налог"],
    "betting": ["ставк", "казино", "букмекер", "беттинг", "слот", "рулетк", "гемблинг", "1xbet", "фонбет", "коэффициент", "экспресс"],
    "esoteric": ["эзотер", "гороскоп", "астролог", "знак зодиак", "таро", "ясновид", "магия", "ритуал", "карм", "чакр", "нумеролог", "ведьм"],
    "animals": ["животн", "кот", "кошк", "собак", "щен", "питомц", "ветерин", "птиц", "приют", "зоопарк"],
    "trash": ["18+", "жестк", "шок", "треш", "драк", "криминал", "убийств", "порно", "взросл", "насили", "авари"],
}

# Слова, которые встречаются везде и создают ложные совпадения.
# Для коротких стемов ("игр", "доме", "суд", "данн") они особенно опасны.
STOP_WORDS = {
    "суд", "игр", "код", "ставк", "банк", "виз", "билет", "тренд",
    "образ", "жизн", "смех", "смешн", "работ", "курс", "авто", "мод",
    "ед", "витамин", "кож", "мем", "шок", "криминал",
}

MAX_POST_WEIGHT = 3.0       # один пост не может дать больше трёх очков
DESCRIPTION_WEIGHT = 6.0    # описание и заголовок весят как два поста
MIN_CONFIDENCE = 0.12       # ниже — тематика считается неопределённой


@dataclass
class ThemeResult:
    """Результат классификации: что нашли и насколько уверены."""

    code: str | None
    label: str | None
    confidence: float
    # CPM-диапазон ниши в рублях за 1000 просмотров (upper уже с запасом +30%).
    cpm_low: int
    cpm_high: int
    demand: str | None
    matches: int
    total_posts: int
    scores: dict[str, float] = field(default_factory=dict)

    @property
    def cpm_mid(self) -> int:
        return int(round((self.cpm_low + self.cpm_high) / 2))

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label,
            "confidence": self.confidence,
            "cpm": {"low": self.cpm_low, "mid": self.cpm_mid, "high": self.cpm_high},
            "demand": self.demand,
            "matches": self.matches,
            "total_posts": self.total_posts,
            "top": [
                {"code": code, "score": round(score, 2)}
                for code, score in sorted(self.scores.items(), key=lambda item: -item[1])[:3]
                if score > 0
            ],
        }


def _normalize(text: str) -> str:
    """Нижний регистр, «ё»→«е», убираем лишние пробелы."""

    return re.sub(r"\s+", " ", (text or "").lower().replace("ё", "е"))


def _score_text(text: str) -> dict[str, float]:
    """Считает попадания стемов в одном тексте. Возвращает веса по категориям."""

    normalized = _normalize(text)
    if not normalized:
        return {}

    scores: dict[str, float] = {}
    for code, stems in STEMS.items():
        hits = 0
        for stem in stems:
            if stem in STOP_WORDS:
                continue
            # Для самых коротких стемов требуем слово на границе, чтобы
            # " доме" не срабатывал внутри «домен».
            if len(stem) <= 4 and not re.search(r"(^|[^а-яa-z])" + re.escape(stem.strip()), normalized):
                continue
            if stem in normalized:
                hits += 1
        if hits:
            scores[code] = float(hits)
    return scores


def _category(code: str) -> dict[str, Any]:
    for item in CATEGORIES:
        if item["code"] == code:
            return item
    raise KeyError(code)


def classify(
    *,
    title: str = "",
    description: str = "",
    texts: list[str] | None = None,
) -> ThemeResult:
    """Определяет тематику по названию, описанию и текстам постов."""

    totals: dict[str, float] = {}
    total_posts = 0
    header_leader = 0.0

    header_text = " ".join(part for part in (title, description) if part)
    if header_text:
        header_scores = _score_text(header_text)
        for code, weight in header_scores.items():
            totals[code] = totals.get(code, 0.0) + min(weight, 4.0) * (DESCRIPTION_WEIGHT / 4.0)
        if header_scores:
            header_leader = min(max(header_scores.values()), 4.0) * (DESCRIPTION_WEIGHT / 4.0)

    matched_posts = 0
    for text in texts or []:
        total_posts += 1
        scores = _score_text(text)
        if not scores:
            continue
        matched_posts += 1
        for code, weight in scores.items():
            totals[code] = totals.get(code, 0.0) + min(weight, MAX_POST_WEIGHT)

    if not totals:
        return ThemeResult(
            code=None,
            label=None,
            confidence=0.0,
            cpm_low=0,
            cpm_high=0,
            demand=None,
            matches=0,
            total_posts=total_posts,
            scores={},
        )

    ranked = sorted(totals.items(), key=lambda item: -item[1])
    leader_code, leader_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0

    # Уверенность: сколько постов дали совпадения + отрыв лидера.
    # Если описание канала прямо называет нишу (header_leader высокий),
    # это сильный сигнал сам по себе: в описании не бывает случайных слов.
    coverage = matched_posts / total_posts if total_posts else 0.0
    dominance = leader_score / (leader_score + second_score) if leader_score else 0.0
    header_bonus = 0.3 if header_leader >= 4.0 else 0.0
    confidence = round(min(1.0, coverage * 0.65 + (dominance - 0.5) * 0.7 + header_bonus), 3)

    weak_posts = coverage < 0.15 and header_leader < 4.0
    if confidence < MIN_CONFIDENCE or weak_posts:
        # Смешанный канал: не выдумываем лидера, берём средний коэффициент,
        # но если явный перевес всё же есть — используем взвешенное среднее.
        low, high = _blended_cpm(totals)
        return ThemeResult(
            code=None,
            label=None,
            confidence=max(0.0, confidence),
            cpm_low=low,
            cpm_high=high,
            demand=None,
            matches=matched_posts,
            total_posts=total_posts,
            scores=totals,
        )

    leader = _category(leader_code)
    # Смешанные каналы: если вторая тематика набрала больше 40% от лидера,
    # усредняем диапазоны двух ниш, а не берём чистого лидера.
    if second_score and second_score / leader_score > 0.4:
        low, high = _blended_cpm(totals, top=2)
        label = f"{leader['label']} + {_category(ranked[1][0])['label']}"
        demand = leader.get("demand")
    else:
        low = apply_market_discount(leader["low"])
        high = apply_market_discount(leader["high"])
        label = leader["label"]
        demand = leader.get("demand")

    return ThemeResult(
        code=leader_code,
        label=label,
        confidence=confidence,
        cpm_low=low,
        cpm_high=high,
        demand=demand,
        matches=matched_posts,
        total_posts=total_posts,
        scores=totals,
    )


def apply_market_discount(value: int | float, factor: float = MARKET_DISCOUNT) -> int:
    """Прайс из справочника -> реальная цена сделки (−30%).

    Справочник — это то, что админы просят; торг почти всегда заканчивается
    ниже. Снижаем обе границы одинаково, чтобы вилка ниши не искажалась.
    """

    return int(round(value * factor / 10.0) * 10)


def _blended_cpm(totals: dict[str, float], top: int = 3) -> tuple[int, int]:
    """Взвешенное среднее диапазонов CPM по самым «тяжёлым» категориям."""

    ranked = sorted(totals.items(), key=lambda item: -item[1])[:top]
    weight_sum = sum(weight for _, weight in ranked)
    if not weight_sum:
        return 0, 0
    low = sum(apply_market_discount(_category(code)["low"]) * weight for code, weight in ranked) / weight_sum
    high = sum(apply_market_discount(_category(code)["high"]) * weight for code, weight in ranked) / weight_sum
    return int(round(low / 10.0) * 10), int(round(high / 10.0) * 10)


def cpm_range(code: str | None) -> dict[str, int]:
    """CPM-диапазон категории (или медианный, если ниша не определена)."""

    if not code:
        # Медиана по всем нишам — на случай смешанного канала.
        mids = sorted(cpm_mid(item) for item in CATEGORIES)
        median = mids[len(mids) // 2]
        return {"low": int(round(median * 0.6 / 10) * 10), "mid": median, "high": int(round(median * 1.5 / 10) * 10)}
    item = _category(code)
    low = apply_market_discount(item["low"])
    high = apply_market_discount(item["high"])
    return {
        "low": low,
        "mid": int(round((low + high) / 2)),
        "high": high,
    }


# Автоматический CTR по тематике. Пользователь не выбирает процент —
# система выводит его из спроса на нишу. Логика: там, где реклама
# конкурирует (крипта, финансы, маркетинг), клики дешевле и их больше;
# в развлекательных нишах люди кликают реже, а «купленная» конверсия
# ниже. Значения — эвристика из разброса публичных бенчмарков
# (как правило 0.8–3 %); конкретные цифры уточняются на своих размещениях.
_CTR_BY_DEMAND: dict[str | None, float] = {
    "максимальный": 2.4,
    "очень высокий": 2.0,
    "высокий": 1.6,
    "средний": 1.2,
    "низкий": 0.9,
    None: 1.2,  # ниша не определена — средний по рынку
}


def auto_ctr(demand: str | None) -> dict[str, Any]:
    """CTR (в процентах) и источник значения — по спросу ниши."""

    percent = _CTR_BY_DEMAND.get(demand or None, _CTR_BY_DEMAND[None])
    if demand is None:
        reason = "ниша не определена — средний по рынку"
    else:
        reason = f"спрос в нише: {demand}"
    return {
        "percent": percent,
        "source": "theme",
        "reason": reason,
        "clicks": 0,
        "cpc": None,
    }
