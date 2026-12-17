"""End-to-end tool handler tests through the central executor."""
from __future__ import annotations

import json

import pytest

from backend.runtime.schemas import ToolStatus


async def _run(runtime, agent, tool, args):
    ctx = runtime["policy"].context_for(agent, str(runtime["workspace"]))
    result = await runtime["executor"].execute(tool, args, ctx)
    assert result.status != ToolStatus.APPROVAL_REQUIRED, result
    return result


@pytest.mark.asyncio
async def test_filesystem_edit_and_search_tools(runtime):
    created = await _run(runtime, "coding", "create_file", {"path": "notes/todo.md", "content": "# Todo\n\n- write tests\n"})
    assert created.success
    edited = await _run(runtime, "coding", "edit_file", {"path": "notes/todo.md", "old_text": "write tests", "new_text": "ship runtime"})
    assert edited.success
    content = (runtime["workspace"] / "notes/todo.md").read_text(encoding="utf-8")
    assert "ship runtime" in content

    found = await _run(runtime, "research", "search_workspace", {"query": "ship runtime"})
    assert found.success and found.result["count"] == 1
    assert found.result["results"][0]["path"] == "notes/todo.md"

    code = await _run(runtime, "research", "search_code", {"query": "def greet", "language": "python"})
    assert code.success and code.result["results"][0]["path"] == "src/app.py"

    doc = await _run(runtime, "research", "search_documentation", {"query": "test project"})
    assert doc.success and doc.result["results"][0]["path"] == "README.md"

    deps = await _run(runtime, "research", "search_dependencies", {"name": "pytest"})
    assert deps.success and deps.result["count"] >= 1


@pytest.mark.asyncio
async def test_git_tools_commit_and_secret_scan(runtime):
    workspace = runtime["workspace"]
    init = await _run(runtime, "coding", "initialize_project", {"path": ".", "git": True})
    assert init.success and init.result["git_initialized"] is True

    commit = await _run(runtime, "coding", "git_commit", {"message": "Initial commit", "add_all": True})
    assert commit.success, commit.error
    log = await _run(runtime, "coding", "git_log", {"limit": 5})
    assert log.success and log.result["commits"][0]["subject"] == "Initial commit"

    secret = "sk-" + "a" * 24
    (workspace / "leak.py").write_text(f'api_key = "{secret}"\n', encoding="utf-8")
    blocked = await _run(runtime, "coding", "git_commit", {"message": "Do not commit", "files": ["leak.py"]})
    assert not blocked.success
    assert "secret" in (blocked.error.message if blocked.error else "").lower() or "secret" in str(blocked.result).lower()


@pytest.mark.asyncio
async def test_project_templates_and_structure(runtime):
    workspace = runtime["workspace"]
    created = await _run(runtime, "coding", "create_project", {"name": "demo-api", "template": "fastapi", "description": "A demo API"})
    assert created.success
    project = workspace / "demo-api"
    assert (project / "app" / "main.py").is_file()
    assert "FastAPI" in (project / "app" / "main.py").read_text(encoding="utf-8")

    again = await _run(runtime, "coding", "create_project", {"name": "demo-api", "template": "fastapi"})
    assert not again.success

    structure = await _run(runtime, "coding", "detect_project_structure", {"path": "demo-api"})
    assert structure.success
    assert structure.result["project_type"] and any(entry.endswith("app/main.py") for entry in structure.result["tree"])

    scaffold = await _run(runtime, "coding", "create_project_structure", {
        "path": "scratch",
        "structure": {"docs": {"guide.md": "# Guide\n"}, "empty": None},
    })
    assert scaffold.success
    assert (workspace / "scratch" / "docs" / "guide.md").is_file()
    assert (workspace / "scratch" / "empty" / ".keep").is_file()


@pytest.mark.asyncio
async def test_document_tools_create_and_inspect_all_formats(runtime):
    docx = await _run(runtime, "document", "create_docx", {
        "path": "out/report.docx",
        "title": "Quarterly Report",
        "blocks": [
            {"kind": "heading", "text": "Summary", "level": 1},
            {"kind": "paragraph", "text": "Revenue grew steadily."},
            {"kind": "list", "items": ["One", "Two"]},
            {"kind": "table", "rows": [["Metric", "Value"], ["Revenue", "42"]]},
        ],
    })
    assert docx.success, docx.error
    inspected = await _run(runtime, "document", "inspect_docx", {"path": "out/report.docx"})
    assert inspected.success and "Quarterly Report" in json.dumps(inspected.result)

    pdf = await _run(runtime, "document", "create_pdf", {
        "path": "out/report.pdf",
        "title": "Quarterly Report",
        "blocks": [{"kind": "paragraph", "text": "Revenue grew steadily."}],
    })
    assert pdf.success, pdf.error
    pdf_info = await _run(runtime, "document", "inspect_pdf", {"path": "out/report.pdf"})
    assert pdf_info.success and "Revenue" in json.dumps(pdf_info.result)

    xlsx = await _run(runtime, "document", "create_xlsx", {
        "path": "out/report.xlsx",
        "sheets": [{"name": "Data", "headers": ["Metric", "Value"], "rows": [["Revenue", 42]]}],
    })
    assert xlsx.success, xlsx.error
    xlsx_info = await _run(runtime, "document", "inspect_xlsx", {"path": "out/report.xlsx"})
    assert xlsx_info.success and "Revenue" in json.dumps(xlsx_info.result)

    pptx = await _run(runtime, "document", "create_pptx", {
        "path": "out/report.pptx",
        "title": "Quarterly Report",
        "subtitle": "Results",
        "slides": [{"title": "Highlights", "bullets": ["Revenue up", "Costs flat"]}],
    })
    assert pptx.success, pptx.error
    pptx_info = await _run(runtime, "document", "inspect_pptx", {"path": "out/report.pptx"})
    assert pptx_info.success and "Highlights" in json.dumps(pptx_info.result)
