"""Пересечение аудитории: анализатор отдаёт уже собранные сеты участников."""

from __future__ import annotations

from backend.analyzer import TelegramAnalyzer


def make_analyzer() -> TelegramAnalyzer:
    return TelegramAnalyzer(api_id=1, api_hash="0" * 32, session_string="")


def test_participant_usernames_returns_stored_sets():
    analyzer = make_analyzer()
    analyzer._participant_usernames["@a"] = {"x", "y"}
    analyzer._participant_usernames["@b"] = {"y", "z"}

    assert analyzer.participant_usernames("@a") == {"x", "y"}
    assert analyzer.participant_usernames("@b") == {"y", "z"}
    assert len(analyzer.participant_usernames("@a") & analyzer.participant_usernames("@b")) == 1


def test_participant_usernames_missing_returns_none():
    analyzer = make_analyzer()
    assert analyzer.participant_usernames("@missing") is None


def test_jaccard_overlap_percent():
    from backend.main import _jaccard

    assert _jaccard({"a", "b"}, {"b", "c"}) == (1, 33.3)
    assert _jaccard(set(), set()) == (0, 0.0)
