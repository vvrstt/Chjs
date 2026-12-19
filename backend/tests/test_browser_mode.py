"""Гостевой (браузерный) режим /api/analyze без initData."""

from __future__ import annotations

import logging

import backend.main as main
from backend.config import Settings
from fastapi.testclient import TestClient


class FakeAnalyzer:
    client = None

    def __init__(self, **_kwargs):
        pass

    async def start(self):
        pass

    async def stop(self):
        pass

    async def analyze(self, _url):
        return {}

    def in_cooldown(self) -> bool:
        return False

    def cache_info(self) -> dict[str, int]:
        return {"size": 0, "maxsize": 0, "ttl_seconds": 0}


class FakeTracker:
    def __init__(self, _client):
        pass

    def attach_notify(self, _fn):
        pass

    def start(self):
        pass

    async def stop(self):
        pass


def _client(monkeypatch, allow_browser: bool) -> TestClient:
    monkeypatch.setattr(main, "TelegramAnalyzer", FakeAnalyzer)
    monkeypatch.setattr(main, "Tracker", FakeTracker)
    settings = Settings(
        api_id=1,
        api_hash="0" * 32,
        telethon_sessions=["session"],
        disable_bot=True,
        allow_browser=allow_browser,
    )
    return TestClient(main.create_app(settings))


def test_analyze_allows_guest_when_browser_mode_enabled(monkeypatch):
    with _client(monkeypatch, allow_browser=True) as client:
        response = client.post("/api/analyze", json={"url": "@durov"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["subscription"] is None


def test_analyze_rejects_guest_when_browser_mode_disabled(monkeypatch):
    with _client(monkeypatch, allow_browser=False) as client:
        response = client.post("/api/analyze", json={"url": "@durov"})
    assert response.status_code == 401


def test_broken_telethon_session_does_not_crash_startup(caplog):
    settings = Settings(
        api_id=1,
        api_hash="0" * 32,
        telethon_sessions=["broken"],
        disable_bot=True,
        allow_browser=True,
    )
    with caplog.at_level(logging.WARNING), TestClient(main.create_app(settings)) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["telegram"] == "error"
    assert "Сессия #1 повреждена" in caplog.text
