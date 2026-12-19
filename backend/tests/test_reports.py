"""Гостевой отчёт: сжатие, подпись и сборка метрик."""

from __future__ import annotations

from backend.reports import (
    build_report_data,
    decode_report,
    encode_report,
    sign_report,
    verify_report,
)


def test_encode_decode_roundtrip_cyrillic():
    data = {
        "title": "Крипто-сигналы 🚀",
        "risk_score": 12,
        "subscribers": 100000,
        "fair_price": 25000.5,
        "top_signals": ["Низкий ER", "Скачки охвата"],
    }
    payload = encode_report(data)
    assert "=" not in payload
    assert decode_report(payload) == data


def test_decode_report_handles_garbage():
    assert decode_report("not-a-valid-payload") is None


def test_sign_and_verify():
    payload = encode_report({"title": "Канал", "risk_score": 5})
    secret = "super-secret"
    sig = sign_report(payload, secret)

    assert len(sig) == 32
    assert verify_report(payload, sig, secret) is True
    assert verify_report(payload, sig + "0", secret) is False
    assert verify_report(payload + "x", sig, secret) is False
    assert verify_report(payload, sig, "") is False
    assert verify_report("", sig, secret) is False
    assert verify_report(payload, "", secret) is False


def test_build_report_data_extracts_metrics():
    result = {
        "entity": {
            "title": "Крипта",
            "username": "crypto",
            "type": "channel",
            "subscribers": 50000,
            "contact": "@manager",
            "comments_status": "включены",
            "age_days": 400,
        },
        "stats": {"median_views": 9000, "er_percent": 7.5, "avg_reactions": 12, "avg_forwards": 3},
        "period": {"mature_median_views": 10000, "trend": {"change_percent": -22}},
        "theme": {"label": "Крипта / трейдинг"},
        "ad": {
            "price": {"mid": 25000},
            "ad_load": {"share_percent": 35},
        },
        "risk": {
            "score": 30,
            "label": "Средний",
            "summary": "Есть вопросы",
            "signals": [
                {"title": "Сигнал 1"},
                {"title": "Сигнал 2"},
                {"title": "Сигнал 3"},
                {"title": "Сигнал 4"},
            ],
        },
        "analyzed_at": "2026-12-09T10:00:00Z",
    }
    report = build_report_data(result)

    assert report["title"] == "Крипта"
    assert report["username"] == "crypto"
    assert report["subscribers"] == 50000
    assert report["reach"] == 10000
    assert report["er_percent"] == 7.5
    assert report["fair_price"] == 25000
    assert report["risk_score"] == 30
    assert report["risk_label"] == "Средний"
    assert report["top_signals"] == ["Сигнал 1", "Сигнал 2", "Сигнал 3"]
    assert report["ad_share_percent"] == 35
    assert report["trend_percent"] == -22
    assert report["analyzed_at"] == "2026-12-09T10:00:00Z"


def test_build_report_data_survives_empty_result():
    report = build_report_data({})
    assert report["title"] is None
    assert report["risk_score"] is None
    assert report["fair_price"] is None
    assert report["top_signals"] == []
