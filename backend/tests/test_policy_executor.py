"""Policy, permission cap, approval and redaction tests."""
from __future__ import annotations

import json

import pytest

from backend.runtime.policy import PolicyEngine, redact_text, sanitize_object
from backend.runtime.schemas import RiskLevel, ToolStatus
from backend.runtime.registry import get_registry


def test_registry_catalog_has_core_categories():
    registry = get_registry()
    names = set(registry.names())
    assert len(names) >= 80
    for name in ("read_file", "edit_file", "run_command", "create_docx", "create_pdf",
                 "create_xlsx", "create_pptx", "git_commit", "create_project",
                 "search_workspace", "web_search"):
        assert name in names
    categories = {definition.category.value for definition in registry.list()}
    assert {"filesystem", "code", "terminal", "documents", "projects", "search", "testing", "git", "web"} <= categories


def test_agent_profiles_cap_tools():
    policy = PolicyEngine(get_registry())
    coding = {tool.name for tool in policy.visible_tools("coding")}
    document = {tool.name for tool in policy.visible_tools("document")}
    reviewer = {tool.name for tool in policy.visible_tools("reviewer")}
    assert "run_command" in coding and "edit_file" in coding
    assert "run_command" not in document and "edit_file" not in document
    assert "create_docx" in document and "create_pdf" in document
    assert "edit_file" not in reviewer and "run_command" not in reviewer
    assert "read_file" in reviewer and "git_diff" in reviewer


@pytest.mark.asyncio
async def test_document_agent_cannot_run_terminal(runtime):
    policy, executor = runtime["policy"], runtime["executor"]
    ctx = policy.context_for("document", str(runtime["workspace"]))
    result = await executor.execute("run_command", {"command": "echo hi"}, ctx)
    assert result.status == ToolStatus.DENIED
    assert result.error and result.error.code == "tool_not_allowed"


@pytest.mark.asyncio
async def test_path_escape_and_sensitive_files_are_denied(runtime):
    policy, executor = runtime["policy"], runtime["executor"]
    ctx = policy.context_for("coding", str(runtime["workspace"]))
    escaped = await executor.execute("read_file", {"path": "../../etc/passwd"}, ctx)
    assert not escaped.success
    assert escaped.status == ToolStatus.DENIED or escaped.error is not None

    secret = await executor.execute("create_file", {"path": ".env", "content": "TOKEN=abc"}, ctx)
    assert not secret.success
    assert secret.status == ToolStatus.DENIED
    assert secret.error and secret.error.code == "permission_denied"
    assert not (runtime["workspace"] / ".env").exists()


@pytest.mark.asyncio
async def test_delete_file_requires_approval_and_can_be_rejected_or_approved(runtime):
    workspace = runtime["workspace"]
    policy, executor, manager = runtime["policy"], runtime["executor"], runtime["manager"]
    target = workspace / "hello.txt"
    assert target.exists()
    ctx = policy.context_for("coding", str(workspace))

    first = await executor.execute("delete_file", {"path": "hello.txt"}, ctx)
    assert first.status == ToolStatus.APPROVAL_REQUIRED
    assert first.approval is not None
    assert first.approval.risk == RiskLevel.HIGH
    assert target.exists()

    store = __import__("backend.runtime.approvals", fromlist=["get_approval_store"]).get_approval_store()
    store.add(first.approval, kind="tool", private={"tool_name": "delete_file", "arguments": {"path": "hello.txt"}, "workspace": str(workspace), "agent": "coding"})
    rejected = await manager.decide_approval(first.approval.approval_id, "reject", "not now")
    assert rejected["approval"]["status"] == "rejected"
    assert target.exists()

    second = await executor.execute("delete_file", {"path": "hello.txt"}, ctx)
    assert second.status == ToolStatus.APPROVAL_REQUIRED
    store.add(second.approval, kind="tool", private={"tool_name": "delete_file", "arguments": {"path": "hello.txt"}, "workspace": str(workspace), "agent": "coding"})
    approved = await manager.decide_approval(second.approval.approval_id, "approve", "ok")
    assert approved["approval"]["status"] == "executed"
    assert not target.exists()
    assert approved["result"]["success"] is True

    with pytest.raises(Exception):
        await manager.decide_approval(second.approval.approval_id, "approve", "again")


def test_redaction_and_sanitization():
    text = redact_text("Authorization: Bearer abcdef123456 api_key=super-secret-value")
    assert "abcdef123456" not in text
    assert "super-secret-value" not in text
    cleaned = sanitize_object({"token": "abc", "nested": {"password": "x", "safe": "value"}, "list": ["sk-1234567890abcdef"]})
    assert cleaned["token"] == "[REDACTED]"
    assert cleaned["nested"]["password"] == "[REDACTED]"
    assert cleaned["nested"]["safe"] == "value"
    assert cleaned["list"] == ["[REDACTED]"]
