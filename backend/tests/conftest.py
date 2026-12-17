"""Shared fixtures for runtime tests."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

import pytest
import pytest_asyncio

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.runtime import agent_core, approvals, events, graph, runs  # noqa: E402
from backend.runtime.audit import AuditLogger  # noqa: E402
from backend.runtime.executor import ToolExecutor  # noqa: E402
from backend.runtime.policy import PolicyEngine  # noqa: E402
from backend.runtime.registry import get_registry  # noqa: E402


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "README.md").write_text("# Demo Workspace\n\nA small test project.\n", encoding="utf-8")
    (root / "hello.txt").write_text("hello world\nsecond line\n", encoding="utf-8")
    src = root / "src"
    src.mkdir()
    (src / "app.py").write_text(
        "def greet(name: str) -> str:\n"
        "    \"\"\"Return a greeting.\"\"\"\n"
        "    return f'Hello, {name}!'\n",
        encoding="utf-8",
    )
    (root / "requirements.txt").write_text("pytest>=8\n", encoding="utf-8")
    return root


@pytest_asyncio.fixture
async def runtime(workspace: Path, tmp_path: Path) -> Dict[str, Any]:
    registry = get_registry()
    policy = PolicyEngine(registry, workspace_roots=[workspace])
    audit = AuditLogger(path=str(tmp_path / "audit.jsonl"))
    executor = ToolExecutor(registry, policy, audit=audit)
    agent_core.set_runtime(policy, executor)
    approvals.reset_approval_store()
    graph.reset_graph_for_tests()
    manager = runs.reset_run_manager_for_tests()
    yield {
        "workspace": workspace,
        "registry": registry,
        "policy": policy,
        "audit": audit,
        "executor": executor,
        "manager": manager,
    }
    agent_core.set_runtime(None, None)  # type: ignore[arg-type]
    approvals.reset_approval_store()
