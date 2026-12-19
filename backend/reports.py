"""Гостевой отчёт: сжатый JSON + HMAC-подпись, stateless-ссылка."""
from __future__ import annotations
import base64, hashlib, hmac, json, zlib
from typing import Any

def encode_report(data: dict[str, Any]) -> str:
    """zlib-сжатие + base64url (без '=')."""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(zlib.compress(raw)).rstrip(b"=").decode("ascii")

def decode_report(payload: str) -> dict[str, Any] | None:
    try:
        padded = payload + "=" * (-len(payload) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        return json.loads(zlib.decompress(raw).decode("utf-8"))
    except Exception:
        return None

def sign_report(payload: str, secret: str) -> str:
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]

def verify_report(payload: str, sig: str, secret: str) -> bool:
    if not payload or not sig or not secret:
        return False
    return hmac.compare_digest(sign_report(payload, secret), sig)

def build_report_data(result: dict[str, Any]) -> dict[str, Any]:
    """Ключевые метрики для отчёта (без служебных полей)."""
    entity = result.get("entity") or {}
    stats = result.get("stats") or {}
    period = result.get("period") or {}
    theme = result.get("theme") or {}
    ad = result.get("ad") or {}
    risk = result.get("risk") or {}
    load = ad.get("ad_load") or {}
    trend = period.get("trend") or {}
    price = ad.get("price") or {}
    return {
        "v": 1,
        "title": entity.get("title"),
        "username": entity.get("username"),
        "type": entity.get("type"),
        "subscribers": entity.get("subscribers") or entity.get("participants"),
        "posts_analyzed": stats.get("posts_analyzed"),
        "reach": period.get("mature_median_views") or stats.get("median_views"),
        "er_percent": stats.get("er_percent"),
        "avg_reactions": stats.get("avg_reactions"),
        "avg_forwards": stats.get("avg_forwards"),
        "theme": theme.get("label"),
        "theme_confidence": theme.get("confidence"),
        "theme_matches": theme.get("matches"),
        "theme_total_posts": theme.get("total_posts"),
        "fair_price": price.get("mid"),
        "risk_score": risk.get("score"),
        "risk_label": risk.get("label"),
        "risk_summary": risk.get("summary"),
        "top_signals": [s.get("title") for s in (risk.get("signals") or [])[:3]],
        "ad_share_percent": load.get("share_percent"),
        "trend_percent": trend.get("change_percent"),
        "comments_status": entity.get("comments_status"),
        "contact": entity.get("contact"),
        "age_days": entity.get("age_days"),
        "analyzed_at": result.get("analyzed_at"),
    }
