"""Pending approval store shared by agent runs and direct tool executions."""
from __future__ import annotations

import copy
import threading
import time
from typing import Any, Dict, List, Optional

from .policy import sanitize_object
from .schemas import ApprovalRequest

TERMINAL_STATUSES = {"approved", "rejected", "executed", "failed", "cancelled"}


class ApprovalStore:
    def __init__(self) -> None:
        self._items: Dict[str, Dict[str, Any]] = {}
        self._private: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    def add(
        self,
        approval: ApprovalRequest | Dict[str, Any],
        *,
        kind: str,
        run_id: Optional[str] = None,
        task_id: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
        private: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if isinstance(approval, ApprovalRequest):
            payload = approval.model_dump(mode="json")
        else:
            payload = copy.deepcopy(dict(approval))
        payload["arguments"] = sanitize_object(payload.get("arguments") or {})
        now = time.time()
        record: Dict[str, Any] = {
            "approval_id": payload["approval_id"],
            "kind": kind,
            "status": "pending",
            "approval": payload,
            "run_id": run_id or payload.get("run_id"),
            "task_id": task_id or payload.get("task_id"),
            "decision": None,
            "reason": None,
            "created_at": now,
            "decided_at": None,
            "result": None,
            "extra": sanitize_object(extra or {}),
        }
        with self._lock:
            existing = self._items.get(record["approval_id"])
            if existing is not None and existing["status"] == "pending" and existing["kind"] == kind:
                return copy.deepcopy(existing)
            self._items[record["approval_id"]] = record
            if private is not None:
                self._private[record["approval_id"]] = copy.deepcopy(private)
        return copy.deepcopy(record)

    def get(self, approval_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._items.get(approval_id)
            return copy.deepcopy(record) if record else None

    def get_private(self, approval_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            private = self._private.get(approval_id)
            return copy.deepcopy(private) if private else None

    def list(self, status: Optional[str] = None, kind: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            items = list(self._items.values())
        if status is not None:
            items = [item for item in items if item["status"] == status]
        if kind is not None:
            items = [item for item in items if item["kind"] == kind]
        return copy.deepcopy(sorted(items, key=lambda item: item["created_at"]))

    def pending(self) -> List[Dict[str, Any]]:
        return self.list(status="pending")

    def resolve(self, approval_id: str, decision: str, reason: Optional[str] = None, status: Optional[str] = None) -> Dict[str, Any]:
        if decision not in {"approve", "reject"}:
            raise ValueError("decision must be 'approve' or 'reject'.")
        with self._lock:
            record = self._items.get(approval_id)
            if record is None:
                raise KeyError(approval_id)
            if record["status"] != "pending":
                raise ValueError(f"Approval {approval_id} is already {record['status']}.")
            record["decision"] = decision
            record["reason"] = reason
            record["decided_at"] = time.time()
            record["status"] = status or ("approved" if decision == "approve" else "rejected")
            return copy.deepcopy(record)

    def update(self, approval_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._items.get(approval_id)
            if record is None:
                return None
            record.update(fields)
            return copy.deepcopy(record)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._private.clear()


_store: Optional[ApprovalStore] = None


def get_approval_store() -> ApprovalStore:
    global _store
    if _store is None:
        _store = ApprovalStore()
    return _store


def reset_approval_store() -> ApprovalStore:
    global _store
    _store = ApprovalStore()
    return _store
