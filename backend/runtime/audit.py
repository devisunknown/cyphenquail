"""Structured, redacted audit logging for tools, approvals and agent runs."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .policy import sanitize_object


class AuditLogger:
    def __init__(self, path: Optional[str] = None, max_memory_events: int = 500):
        default = Path.cwd() / ".cyphenquial" / "audit.jsonl"
        self.path = Path(path or os.getenv("CYPHENQUIAL_AUDIT_LOG", str(default)))
        self._lock = threading.Lock()
        self._events: List[Dict[str, Any]] = []
        self.max_memory_events = max_memory_events

    def log(self, event_type: str, data: Dict[str, Any], **fields: Any) -> Dict[str, Any]:
        event: Dict[str, Any] = {
            "timestamp": time.time(),
            "event": event_type,
            **fields,
            "data": sanitize_object(data),
        }
        with self._lock:
            self._events.append(event)
            if len(self._events) > self.max_memory_events:
                self._events = self._events[-self.max_memory_events:]
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event, default=str) + "\n")
            except OSError:
                # Audit persistence must never break the tool call; the
                # in-memory ring buffer still has the event for the API.
                pass
        return event

    def recent(self, limit: int = 100, event_type: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            events = list(self._events)
        if event_type:
            events = [event for event in events if event.get("event") == event_type]
        return events[-limit:]


_audit: Optional[AuditLogger] = None


def get_audit() -> AuditLogger:
    global _audit
    if _audit is None:
        _audit = AuditLogger()
    return _audit
