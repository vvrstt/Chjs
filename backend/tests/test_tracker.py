"""Слежка 24 часа: вердикт по точкам и лимиты Tracker без сети."""

from __future__ import annotations

from backend.tracker import MAX_CHANNELS, Tracker, verdict_from_points


def _points(*views: int) -> list[dict]:
    return [{"t": i * 3600, "views": v} for i, v in enumerate(views)]


def test_verdict_flat_shelf():
    verdict = verdict_from_points(_points(1000, 2000, 2001, 2002, 2003, 2004))
    assert verdict is not None
    assert verdict["verdict"] == "накрутка"
    assert "полка" in verdict["reason"]


def test_verdict_staircase_jumps():
    verdict = verdict_from_points(_points(10, 11, 30, 31, 60, 61))
    assert verdict is not None
    assert verdict["verdict"] == "накрутка"
    assert "лесенк" in verdict["reason"]


def test_verdict_sharp_start_and_drop():
    verdict = verdict_from_points(_points(80, 81, 82, 83))
    assert verdict is not None
    assert verdict["verdict"] == "накрутка"
    assert "обрыв" in verdict["reason"]


def test_verdict_live_growth():
    verdict = verdict_from_points(_points(10, 25, 40, 60))
    assert verdict is not None
    assert verdict["verdict"] == "живой прирост"


def test_verdict_too_few_points():
    assert verdict_from_points([]) is None
    assert verdict_from_points(_points(10, 20)) is None


def _add(tracker: Tracker, user_id: int, channel_id: int, is_premium: bool = False):
    return tracker.add(
        user_id,
        is_premium,
        channel_id=channel_id,
        access_hash=channel_id * 10,
        post_id=channel_id * 100,
        title=f"Channel {channel_id}",
        username=f"ch{channel_id}",
    )


def test_add_deduplicates_channel_and_keeps_both_subscribers():
    tracker = Tracker(client=None)
    ok1, _ = _add(tracker, 1, 100)
    ok2, _ = _add(tracker, 2, 100)
    assert ok1 and ok2
    assert len(tracker._watches) == 1
    watch = tracker._watches[100]
    assert watch.subscribers == {1, 2}
    assert tracker.active_count(1) == 1
    assert tracker.active_count(2) == 1
    assert tracker.snapshot(2)[0]["channel_id"] == 100


def test_add_free_limit():
    tracker = Tracker(client=None)
    for channel_id in (1, 2, 3):
        ok, _ = _add(tracker, 1, channel_id)
        assert ok
    # повтор того же канала не тратит слот
    ok, _ = _add(tracker, 1, 1)
    assert ok
    ok, message = _add(tracker, 1, 4)
    assert not ok
    assert "Лимит слежки" in message
    assert tracker.active_count(1) == 3


def test_add_global_queue_limit():
    tracker = Tracker(client=None)
    for index in range(MAX_CHANNELS):
        user_id = index // 3 + 1  # бесплатный лимит — 3 канала на пользователя
        ok, _ = _add(tracker, user_id, 1000 + index)
        assert ok
    ok, message = _add(tracker, 999, 5000)
    assert not ok
    assert "Очередь слежки заполнена" in message
