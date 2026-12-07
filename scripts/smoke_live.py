#!/usr/bin/env python3
"""Проверка живого API: /health и /api/analyze на реальном канале.

Зачем: тесты с фейковым Telethon не ловят проблемы настоящего Telegram —
FloodWait, сменившиеся поля, слишком тяжёлую выборку. Этот скрипт дергает
продовый сервис и проверяет форму ответа.

Запуск (нужен BOT_TOKEN в окружении или в .env):
    python scripts/smoke_live.py @durov
    python scripts/smoke_live.py https://t.me/telegram --url https://adways.onrender.com

Скрипт использует только stdlib: requests не нужен.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

try:  # .env подхватываем, чтобы не вводить токен руками
    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env", override=False)
except ImportError:  # pragma: no cover
    pass

import os

try:
    from backend.dev_init_data import build_init_data
except ImportError:  # pragma: no cover
    from dev_init_data import build_init_data


def request_json(url: str, *, method: str = "GET", payload: dict | None = None, headers: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    with urllib.request.urlopen(req, timeout=120) as response:
        return response.status, json.loads(response.read().decode())


def check(condition: bool, message: str, failures: list[str]) -> None:
    print(("PASS  " if condition else "FAIL  ") + message)
    if not condition:
        failures.append(message)


def main() -> int:
    parser = argparse.ArgumentParser(description="Живая проверка Chjs API")
    parser.add_argument("target", nargs="?", default="@durov", help="@username или ссылка")
    parser.add_argument("--url", default="https://adways.onrender.com", help="базовый URL сервиса")
    args = parser.parse_args()

    base = args.url.rstrip("/")
    failures: list[str] = []

    print("== /health ==")
    try:
        status, health = request_json(base + "/health")
        check(status == 200, "health отвечает 200", failures)
        check(health.get("status") == "ok", "status=ok", failures)
        check(health.get("telegram") == "ok", "telegram=ok", failures)
        ttl = (health.get("cache") or {}).get("ttl_seconds")
        check(ttl == 3600, f"TTL кэша 3600 (получено {ttl})", failures)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print("FAIL  /health недоступен:", exc)
        return 1

    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        print("\nBOT_TOKEN не задан — пропускаю /api/analyze (нужна подпись initData).")
        return 0 if not failures else 1

    init_data = build_init_data(token, {"id": 1, "first_name": "Smoke", "username": "smoke"})
    print(f"\n== /api/analyze {args.target} ==")
    try:
        status, payload = request_json(
            base + "/api/analyze",
            method="POST",
            payload={"url": args.target, "init_data": init_data},
            headers={"X-Telegram-Init-Data": init_data},
        )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        print(f"FAIL  HTTP {exc.code}: {body[:400]}")
        return 1

    check(status == 200 and payload.get("ok") is True, "ответ ok", failures)
    data = payload.get("data") or {}
    entity = data.get("entity") or {}
    print(f"      канал: {entity.get('title')} ({entity.get('type_label')}), "
          f"подписчиков: {entity.get('subscribers') or entity.get('participants')}")

    for field in ("capabilities", "period", "theme", "ad", "stats", "risk"):
        check(field in data, f"поле {field} присутствует", failures)

    caps = data.get("capabilities") or {}
    check(caps.get("has_er") is (entity.get("type") == "channel"), "capabilities.has_er по типу ресурса", failures)

    period = data.get("period") or {}
    if period:
        print(f"      окно: {period.get('actual_days')} дн, срезов: {len(period.get('slices') or [])}, "
              f"зрелых постов: {period.get('mature_posts')}")
        check(len(period.get("slices") or []) == 3, "три среза по 30 дней", failures)

    theme = data.get("theme") or {}
    if theme:
        print(f"      тематика: {theme.get('label')} (уверенность {theme.get('confidence')}), "
              f"CPM {theme.get('cpm')}")

    ad = data.get("ad")
    if ad:
        price = ad.get("price") or {}
        cpm = ad.get("cpm") or {}
        ctr = ad.get("ctr") or {}
        print(f"      охват: {ad.get('reach_estimate')}, "
              f"цена: {price.get('low')}–{price.get('high')} ₽ (медиана {price.get('mid')})")
        print(f"      CPM ниши: {cpm.get('low')}–{cpm.get('high')} ₽")
        if ctr:
            print(f"      CTR авто: {ctr.get('percent')}% ({ctr.get('reason')}), "
                  f"переходов ≈ {ctr.get('clicks')}, цена перехода ≈ {ctr.get('cpc')} ₽")
            check(ctr.get("source") == "theme", "CTR посчитан по тематике", failures)
            check(0.3 <= float(ctr.get("percent") or 0) <= 5.0, "CTR в разумном коридоре", failures)

    risk = data.get("risk") or {}
    print(f"      риск: {risk.get('score')}/100 ({risk.get('label')}), признаков: {risk.get('signals_count')}")

    print()
    if failures:
        print(f"Провалено проверок: {len(failures)}")
        return 1
    print("Все живые проверки пройдены")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
