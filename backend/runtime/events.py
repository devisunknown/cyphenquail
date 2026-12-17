"""In-process run event buses and cancellation flags.

Events are intentionally lightweight (plain dicts) so the SSE endpoint can
stream them without touching the LangGraph checkpointer.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional


class RunBus:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._lock = threading.Lock()
        self._events: List[Dict[str, Any]] = []
        self._seq = 0
        self.cancelled = False
        self.closed = False

    def publish(self, event_type: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with self._lock:
            self._seq += 1
            event = {
                "seq": self._seq,
                "type": event_type,
                "timestamp": time.time(),
                "data": data or {},
                "run_id": self.run_id,
            }
            self._events.append(event)
            return event

    def events(self, after_seq: int = 0) -> List[Dict[str, Any]]:
        with self._lock:
            return [event for event in self._events if event["seq"] > after_seq]

    def snapshot(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._events)

    def cancel(self) -> None:
        with self._lock:
            self.cancelled = True

    def is_cancelled(self) -> bool:
        with self._lock:
            return self.cancelled

    def close(self) -> None:
        with self._lock:
            self.closed = True


_buses: Dict[str, RunBus] = {}
_buses_lock = threading.Lock()


def get_bus(run_id: str) -> RunBus:
    with _buses_lock:
        bus = _buses.get(run_id)
        if bus is None:
            bus = RunBus(run_id)
            _buses[run_id] = bus
        return bus


def publish(run_id: str, event_type: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return get_bus(run_id).publish(event_type, data)


def request_cancel(run_id: str) -> None:
    get_bus(run_id).cancel()


def is_cancelled(run_id: str) -> bool:
    return get_bus(run_id).is_cancelled()


def close_bus(run_id: str) -> None:
    get_bus(run_id).close()


def forget_bus(run_id: str) -> None:
    with _buses_lock:
        _buses.pop(run_id, None)
