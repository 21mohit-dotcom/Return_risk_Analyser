"""The training run's evaluation report (models/evaluation_report.json).

Training writes it (ml/src/returnguard_ml/model/evaluation.py); the API only reads
it. The file is read again only when it changes on disk, so a retrain shows up
without restarting the API.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from app.services.errors import NotFoundError

_lock = threading.Lock()
_cache: dict[Path, tuple[float, dict[str, Any]]] = {}

MISSING = (
    "No evaluation report yet. It is written by training: run "
    "`docker compose --profile setup run --rm setup` (it retrains once), then reload."
)


def load_report(path: Path) -> dict[str, Any]:
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError as exc:
        raise NotFoundError(MISSING) from exc
    with _lock:
        hit = _cache.get(path)
        if hit is not None and hit[0] == mtime:
            return hit[1]
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        _cache[path] = (mtime, data)
        return data
