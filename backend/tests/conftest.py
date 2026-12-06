"""Гарантирует импорт пакета `backend` при запуске `pytest` из папки backend/.

Локально тесты обычно запускают так:
    cd backend && python -m pytest tests -q
В этом случае в sys.path нет корня репозитория, и `import backend` падает.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
