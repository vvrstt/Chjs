"""Фоновая слежка за просмотрами одного поста канала 24 часа.

Пишет точки (время, просмотры) раз в час, в конце присылает вердикт
в Telegram. Чистая функция вердикта отделена от сети и тестируется
без Telethon.
"""

from __future__ import annotations

import asyncio
import html
import logging
import random
import time
from dataclasses import dataclass, field

logger = logging.getLogger("chjs.tracker")

FREE_LIMIT = 3
PREMIUM_LIMIT = 10
MAX_CHANNELS = 40          # глобальный лимит одновременно отслеживаемых уникальных каналов
INTERVAL_SECONDS = 3600.0  # раз в час
DURATION_SECONDS = 24 * 3600.0
JITTER = (2.5, 4.5)        # пауза между запросами в обходе


def verdict_from_points(points: list[dict]) -> dict | None:
    """Принимает точки [{t, views}] по порядку. Возвращает {verdict, reason, ...} или None если данных мало."""
    if len(points) < 3:
        return None
    views = [p.get("views") or 0 for p in points]
    total = views[-1]
    if total <= 0:
        return None
    first = views[0]
    first_share = first / total
    late = total - first
    # >70% за первый час и почти нет прироста после
    if first_share > 0.7 and late < total * 0.1:
        return {
            "verdict": "накрутка",
            "reason": "более 70% охвата набралось за первый час с резким обрывом",
            "first_share": round(first_share * 100, 1),
        }
    # «лесенка»: скачок (>15%), за которым полка (<5%)
    jumps = sum(
        1
        for i in range(1, len(views) - 1)
        if views[i] > views[i - 1] * 1.15 and views[i + 1] < views[i] * 1.05
    )
    if jumps >= 2:
        return {
            "verdict": "накрутка",
            "reason": "прирост идёт «лесенкой» (ступенчатые скачки)",
            "jumps": jumps,
        }
    # «ровная полка»: после первой трети точек половина+ переходов почти без прироста (<=2%)
    start = max(1, len(views) // 3)
    flat = sum(
        1
        for i in range(start, len(views))
        if views[i - 1] > 0 and abs(views[i] - views[i - 1]) <= views[i - 1] * 0.02
    )
    if flat >= max(3, len(views) // 2):
        return {"verdict": "накрутка", "reason": "ровная полка прироста", "flat": flat}
    return {
        "verdict": "живой прирост",
        "reason": "плавный органический набор",
        "first_share": round(first_share * 100, 1),
    }


@dataclass
class Watch:
    channel_id: int
    access_hash: int
    post_id: int
    title: str
    username: str | None
    started_at: float
    subscribers: set[int] = field(default_factory=set)
    points: list[dict] = field(default_factory=list)
    last_views: int | None = None


class Tracker:
    def __init__(self, client):
        self.client = client
        # shortcut: слежки живут в памяти процесса, теряются при рестарте Render; для персистентности нужен журнал как у подписок.
        self._watches: dict[int, Watch] = {}
        self._slots: dict[int, set[int]] = {}
        self._sem = asyncio.Semaphore(1)   # единый семафор для фоновых вызовов
        self._worker: asyncio.Task | None = None
        self._paused_until = 0.0
        self._notify = None  # async callable(user_id:int, text:str)

    def attach_notify(self, notify):
        self._notify = notify

    def start(self):
        if self._worker is None:
            self._worker = asyncio.create_task(self._loop(), name="chjs-tracker")

    async def stop(self):
        if self._worker:
            self._worker.cancel()
            try:
                await self._worker
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._worker = None

    def limit_for(self, is_premium: bool) -> int:
        return PREMIUM_LIMIT if is_premium else FREE_LIMIT

    def active_count(self, user_id: int) -> int:
        return len(self._slots.get(user_id, set()))

    def snapshot(self, user_id: int) -> list[dict]:
        return [
            {
                "channel_id": cid,
                "title": w.title,
                "username": w.username,
                "started_at": w.started_at,
                "points": len(w.points),
            }
            for cid, w in self._watches.items()
            if user_id in w.subscribers
        ]

    def add(
        self,
        user_id: int,
        is_premium: bool,
        *,
        channel_id: int,
        access_hash: int,
        post_id: int,
        title: str,
        username: str | None,
    ) -> tuple[bool, str]:
        """Дедупликация по channel_id (один канал — одно наблюдение, много подписчиков)."""
        if channel_id not in self._watches and len(self._watches) >= MAX_CHANNELS:
            return False, "Очередь слежки заполнена, попробуйте через пару часов"
        my = self._slots.setdefault(user_id, set())
        if channel_id not in my and len(my) >= self.limit_for(is_premium):
            return False, f"Лимит слежки исчерпан ({self.limit_for(is_premium)} каналов). Премиум — до {PREMIUM_LIMIT}."
        watch = self._watches.get(channel_id)
        if watch is None:
            watch = Watch(
                channel_id=channel_id,
                access_hash=access_hash,
                post_id=post_id,
                title=title,
                username=username,
                started_at=time.time(),
            )
            self._watches[channel_id] = watch
        watch.subscribers.add(user_id)
        my.add(channel_id)
        return True, "Слежка включена на 24 часа — итог придёт в этот чат."

    # -- фоновый цикл ------------------------------------------------------

    async def _loop(self):
        while True:
            await asyncio.sleep(INTERVAL_SECONDS)
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("Ошибка фоновой слежки")

    async def _tick(self):
        now = time.time()
        if now < self._paused_until:
            return
        # завершаем просроченные
        for cid in [c for c, w in self._watches.items() if now - w.started_at >= DURATION_SECONDS]:
            await self._finish(cid)
        # обходим активные последовательно с jitter
        for cid, watch in list(self._watches.items()):
            if time.time() < self._paused_until:
                return
            await asyncio.sleep(random.uniform(*JITTER))
            await self._check(cid, watch)

    async def _check(self, cid, watch):
        try:
            async with self._sem:
                from telethon import errors
                from telethon.tl.types import InputPeerChannel

                peer = InputPeerChannel(watch.channel_id, watch.access_hash)
                msgs = await self.client.get_messages(peer, ids=[watch.post_id])
                views = getattr(msgs[0], "views", None) if msgs else None
        except errors.FloodWaitError as e:
            pause = e.seconds if e.seconds <= 120 else 120
            self._paused_until = time.time() + pause
            logger.warning("Слежка: FloodWait %s сек — пауза", e.seconds)
            return
        except Exception as exc:  # noqa: BLE001
            logger.debug("Слежка: не удалось прочитать пост %s: %s", cid, exc)
            return
        if views is None:
            return
        watch.last_views = views
        watch.points.append({"t": int(time.time()), "views": int(views)})
        if len(watch.points) >= 8:
            verdict = verdict_from_points(watch.points)
            if verdict and verdict.get("verdict") == "накрутка":
                await self._finish(cid)  # накрутку определили досрочно — итог отправит _finish

    async def _finish(self, cid):
        watch = self._watches.pop(cid, None)
        if watch is None:
            return
        verdict = verdict_from_points(watch.points) or {
            "verdict": "нет данных",
            "reason": "не удалось собрать просмотры",
        }
        for uid in list(watch.subscribers):
            slots = self._slots.get(uid)
            if slots is not None:
                slots.discard(cid)
                if not slots:
                    del self._slots[uid]
        await self._notify_verdict(cid, watch, verdict, final=True)

    async def _notify_verdict(self, cid, watch, verdict, final=False):
        if self._notify is None:
            return
        text = self._format(watch, verdict, final)
        for uid in watch.subscribers:
            try:
                await self._notify(uid, text)
            except Exception:  # noqa: BLE001
                logger.warning("Не удалось уведомить %s о слежке", uid, exc_info=True)

    def _format(self, watch, verdict, final):
        value = verdict.get("verdict")
        if value == "накрутка":
            label = "🔴 Накрутка"
        elif value == "нет данных":
            label = "⚪️ Нет данных"
        else:
            label = "🟢 Живой прирост"
        head = "Итог слежки" if final else "⚠️ Досрочный итог слежки"
        pts = watch.points
        curve = " → ".join(str(p["views"]) for p in pts[-12:]) if pts else "—"
        return (
            f"<b>{head}: {html.escape(watch.title or '')}</b>\n"
            f"{label}: {verdict.get('reason')}\n\n"
            f"Точек: {len(pts)}/24 · просмотры: {curve}\n"
            + (f"Первый час: {verdict.get('first_share')}% от итога\n" if verdict.get("first_share") is not None else "")
            + (f"Скачков: {verdict.get('jumps')}\n" if verdict.get("jumps") is not None else "")
        )
