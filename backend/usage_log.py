"""Local JSONL usage log. Deliberately excludes request contents and secrets."""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_ROOT = Path(__file__).resolve().parent.parent


def usage_log_path() -> Path:
    configured = os.getenv("USAGE_LOG_PATH")
    return Path(configured).expanduser() if configured else _ROOT / "data" / "usage" / "events.jsonl"


def record_usage(event: str, *, user: Any = None, session_ref: str | None = None, **details: Any) -> None:
    """Append one redacted event; telemetry failures must never break app requests."""
    try:
        path = usage_log_path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            path.parent.chmod(0o700)
        except OSError:
            pass
        item: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "event": event,
        }
        if user is not None:
            item["user_id"] = user.id
            item["username"] = user.username
            item["role"] = user.role
        if session_ref:
            item["session_ref"] = session_ref[:16]
        item.update(details)
        line = (json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        with _LOCK:
            fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
            try:
                os.write(fd, line)
                try:
                    os.fchmod(fd, 0o600)
                except OSError:
                    pass
            finally:
                os.close(fd)
    except Exception:
        # Usage collection is best-effort and must not affect core functionality.
        return
