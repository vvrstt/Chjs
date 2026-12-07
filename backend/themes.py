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

# Коэффициенты относительно базового CPM. Порядок повторяет рыночный:
# трэш и мемы дешевле всего, крипта/недвижимость/юриспруденция — дороже.
# Источники сходятся в относительном порядке: gdetraffic (CPM по нишам),
# Telega.in/ppc.world (минимальные CPM: юмор 167 ₽ → крипта 349 ₽),
# Gooroo Tools / «Точка Рекламы» (цена поста: мемы 1–3 тыс. → бизнес 15–25 тыс.).
CATEGORIES: list[dict[str, Any]] = [
    {"code": "realty", "label": "Недвижимость", "cpm": 3.2},
    {"code": "law", "label": "Юриспруденция", "cpm": 3.0},
    {"code": "crypto", "label": "Крипта / трейдинг", "cpm": 2.8},
    {"code": "invest", "label": "Инвестиции / финансы", "cpm": 2.6},
    {"code": "business", "label": "Бизнес / предпринимательство", "cpm": 2.0},
    {"code": "marketing", "label": "Маркетинг / PR", "cpm": 1.9},
    {"code": "it", "label": "IT / технологии", "cpm": 1.7},
    {"code": "education", "label": "Образование / курсы", "cpm": 1.5},
    {"code": "health", "label": "Здоровье / медицина", "cpm": 1.3},
    {"code": "psychology", "label": "Психология / саморазвитие", "cpm": 1.2},
    {"code": "fitness", "label": "Фитнес / спорт", "cpm": 1.2},
    {"code": "travel", "label": "Путешествия / туризм", "cpm": 1.1},
    {"code": "lifestyle", "label": "Лайфстайл", "cpm": 1.0},
    {"code": "kids", "label": "Дети / родители", "cpm": 1.0},
    {"code": "food", "label": "Еда / кулинария", "cpm": 0.9},
    {"code": "auto", "label": "Авто", "cpm": 0.9},
    {"code": "art", "label": "Искусство / дизайн", "cpm": 0.9},
    {"code": "music", "label": "Музыка / кино", "cpm": 0.8},
    {"code": "games", "label": "Игры", "cpm": 0.8},
    {"code": "news", "label": "Новости федеральные", "cpm": 0.8},
    {"code": "animals", "label": "Животные", "cpm": 0.7},
    {"code": "news_region", "label": "Новости региональные", "cpm": 0.4},
    {"code": "humor", "label": "Юмор / мемы", "cpm": 0.45},
    {"code": "esoteric", "label": "Эзотерика / гороскопы", "cpm": 0.35},
    {"code": "quotes", "label": "Цитаты / мотивация", "cpm": 0.35},
    {"code": "betting", "label": "Ставки / казино", "cpm": 0.3},
    {"code": "trash", "label": "18+ / трэш / шок", "cpm": 0.25},
]

BASE_CPM_RUB = 700
CPM_SPREAD = 0.35  # вилка ±35% вокруг базовой цены категории

# Стемы ищутся как подстроки, поэтому пишем основы, а не полные слова.
# Регистр снимается, «ё» приводится к «е».
STEMS: dict[str, list[str]] = {
    "realty": ["недвиж", "квартир", "ипотек", "новостро", "застрой", "аренд", "риэлт", "доме", "жк ", "метраж"],
    "law": ["юрист", "юриспруд", "закон", "адвокат", "суд", "право", "штраф", "договор", "нотариу", "госуслуг"],
    "crypto": ["крипт", "биткоин", "bitcoin", "btc", "ethereum", "эфир", "токен", "блокчейн", "трейд", "альткоин", "дефи", "defi", "майнинг", "p2p", "exchange"],
    "invest": ["инвест", "акци", "фондов", "брокер", "дивиденд", "портфел", "облигац", "сбер", "ставк", "капитал", "финанс", "банк"],
    "business": ["бизнес", "предприним", "стартап", "компан", "прибыл", "выручк", "франшиз", "сотрудник", "менедж", "b2b", "продаж", "маржин"],
    "marketing": ["маркетинг", "реклам", "smm", "таргет", "продвиж", "бренд", "копирайт", "воронк", "pr ", "контент-маркет", "трафик", "лидогенер"],
    "it": ["программ", "разработ", "айти", "it ", "код", "python", "javascript", "нейросет", "искусственн", "алгоритм", "сервер", "github", "телеграм-бот", "devops", "данн"],
    "education": ["обучен", "курс", "урок", "экзамен", "егэ", "образован", "школ", "универ", "студент", "лекци", "репетит", "вебинар", "навык"],
    "health": ["здоров", "медиц", "врач", "болезн", "симптом", "лечен", "препарат", "клиник", "диагноз", "витамин", "иммун", "терапи"],
    "psychology": ["психолог", "психик", "осознанн", "медитац", "саморазв", "мотивац", "депресс", "тревог", "отношен", "личностн", "привычк"],
    "fitness": ["фитнес", "трениров", "спорт", "качалк", "мышц", "похуден", "бег ", "марафон", "йог", "упражнен", "жим", "кроссфит"],
    "travel": ["путешеств", "туризм", "отел", "авиабилет", "билет", "виз", "страны", "отдых", "курорт", "билет", "поездк", "экскурси"],
    "lifestyle": ["жизн", "стил", "мод", "красот", "уход", "образ", "внешн", "одежд", "тренд", "бьюти", "космет", "шопинг"],
    "kids": ["дет", "ребен", "малыш", "школьник", "родител", "мам", "пап", "воспитан", "подгузник", "игрушк", "садик"],
    "food": ["ед", "кулинар", "рецепт", "готов", "блюд", "кафе", "ресторан", "продукт", "выпечк", "десерт", "повар", "меню"],
    "auto": ["авто", "машин", "автомоб", "двигател", "шин", "бензин", "водител", "дтп", "техосмотр", "пробег", "электромоб"],
    "art": ["искусств", "дизайн", "художник", "картин", "иллюстр", "график", "архитектур", "творчеств", "интерьер", "фотограф"],
    "music": ["музык", "песн", "концерт", "альбом", "кино", "фильм", "сериал", "актер", "трек", "плейлист", "премьер"],
    "games": ["игр", "гейм", "steam", "плейстейшн", "playstation", "xbox", "киберспорт", "стрим", "геймплей", "моб.игр", "dota", "cs2"],
    "news": ["новост", "срочн", "сообща", "источник", "пресс-служб", "произошл", "заявлен", "минобр", "кремл", "госдум", "украин", "сводк"],
    "animals": ["животн", "кот", "кошк", "собак", "щен", "питомц", "vet", "ветерин", "птиц", "приют", "зоопарк"],
    "news_region": ["регион", "город", "област", "район", "местн", "мэр", "губернатор", "жкх", "администрац", "ул.", "пр-т"],
    "humor": ["мем", "юмор", "шутк", "смешн", "прикол", "анекдот", "ржач", "смех", "мемн", "wat", "лол", "кек"],
    "esoteric": ["эзотер", "гороскоп", "астролог", "знак зодиак", "таро", "ясновид", "магия", "ритуал", "карм", "чакр", "нумеролог", "ведьм"],
    "quotes": ["цитат", "высказыван", "мысли", "мотиватор", "афоризм", "вдохнов", "успех", "мудрост", "совет дня"],
    "betting": ["ставк", "казино", "букмекер", "беттинг", "букмекер", "слот", "рулетк", "гемблинг", "1xbet", "фонбет", "коэффициент", "экспресс"],
    "trash": ["18+", "жёстк", "жестк", "шок", "треш", "жёст", "драк", "криминал", "убийств", "порно", "взросл", "насили", "авари"],
}

# Слова, которые встречаются везде и создают ложные совпадения.
# Для коротких стемов ("игр", "доме", "суд", "данн") они особенно опасны.
STOP_WORDS = {
    "данн", "суд", "игр", "доме", "код", "право", "ставк", "банк", "виз",
    "билет", "тренд", "образ", "жизн", "смех", "смешн", "мысл",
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
    cpm_multiplier: float
    matches: int
    total_posts: int
    scores: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label,
            "confidence": self.confidence,
            "cpm_multiplier": self.cpm_multiplier,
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
            cpm_multiplier=1.0,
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
        blended = _blended_multiplier(totals)
        return ThemeResult(
            code=None,
            label=None,
            confidence=max(0.0, confidence),
            cpm_multiplier=blended,
            matches=matched_posts,
            total_posts=total_posts,
            scores=totals,
        )

    leader = _category(leader_code)
    # Смешанные каналы: если вторая тематика набрала больше 40% от лидера,
    # считаем коэффициент как взвешенное среднее двух, а не чистый лидер.
    if second_score and second_score / leader_score > 0.4:
        multiplier = _blended_multiplier(totals, top=2)
        label = f"{leader['label']} + {_category(ranked[1][0])['label']}"
    else:
        multiplier = leader["cpm"]
        label = leader["label"]

    return ThemeResult(
        code=leader_code,
        label=label,
        confidence=confidence,
        cpm_multiplier=round(multiplier, 2),
        matches=matched_posts,
        total_posts=total_posts,
        scores=totals,
    )


def _blended_multiplier(totals: dict[str, float], top: int = 3) -> float:
    """Взвешенное среднее коэффициентов по самым «тяжёлым» категориям."""

    ranked = sorted(totals.items(), key=lambda item: -item[1])[:top]
    weight_sum = sum(weight for _, weight in ranked)
    if not weight_sum:
        return 1.0
    blended = sum(_category(code)["cpm"] * weight for code, weight in ranked) / weight_sum
    return round(blended, 2)


def cpm_range(multiplier: float) -> dict[str, int]:
    """Вилка CPM в рублях за 1000 просмотров для коэффициента."""

    base = BASE_CPM_RUB * max(0.05, multiplier)
    low = int(round(base * (1 - CPM_SPREAD) / 10.0) * 10)
    high = int(round(base * (1 + CPM_SPREAD) / 10.0) * 10)
    return {"low": low, "high": high, "mid": int(round(base / 10.0) * 10)}
