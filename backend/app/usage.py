"""Persistent daily request counters for external API usage (STT/TTS).

Counts are keyed by an arbitrary label (e.g. "stt:groq", "tts:groq") and reset
when the UTC date rolls over. State is persisted to a JSON file so counts
survive backend restarts within the same UTC day.
"""

import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()


def _store_path() -> Path:
    return Path(settings.usage_counter_file)


def _load() -> dict:
    try:
        with _store_path().open("r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
        pass
    return {}


def _save(data: dict) -> None:
    path = _store_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f)
        tmp.replace(path)
    except OSError as e:
        logger.warning("Failed to persist usage counters to %s: %s", path, e)


def record(label: str) -> int:
    """Increment and persist the running daily count for ``label``.

    Returns the new count for the current UTC day. Resets automatically when the
    stored date no longer matches today (UTC).
    """
    today = datetime.now(timezone.utc).date().isoformat()
    with _lock:
        data = _load()
        if data.get("date") != today:
            data = {"date": today, "counts": {}}
        counts = data.setdefault("counts", {})
        count = int(counts.get(label, 0)) + 1
        counts[label] = count
        _save(data)
    return count
