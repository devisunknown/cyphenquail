"""Workspace-scoped filesystem tools."""
from __future__ import annotations

import fnmatch
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import Field

from ..policy import is_sensitive_path
from ..registry import get_registry
from ..schemas import Permission, RiskLevel, ToolArgs, ToolCategory, ToolContext
from ..workspace import (
    Workspace,
    WorkspaceError,
    is_binary,
    line_range,
    read_text,
)

registry = get_registry()
FS_R = [Permission.FILESYSTEM_READ]
FS_W = [Permission.FILESYSTEM_READ, Permission.FILESYSTEM_WRITE]
FS_D = [Permission.FILESYSTEM_READ, Permission.FILESYSTEM_WRITE, Permission.FILESYSTEM_DELETE]


def _ws(ctx: ToolContext) -> Workspace:
    return Workspace.open(ctx.workspace)


def _guard_sensitive(ctx: ToolContext, ws: Workspace, path: Path) -> None:
    # Defense-in-depth: policy normally catches this before execution.
    if is_sensitive_path(ws.rel(path)):
        raise WorkspaceError("Refusing to access a sensitive/credential path.")


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


class ReadFileArgs(ToolArgs):
    path: str = Field(description="Workspace-relative file path")
    encoding: Optional[str] = Field(default=None, description="Text encoding override, e.g. utf-8")
    max_bytes: int = Field(default=200_000, ge=1, le=1_000_000)


@registry.tool(
    name="read_file",
    description="Read a text file from the workspace. Detects binary files and caps large output.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=ReadFileArgs,
)
async def read_file(ctx: ToolContext, args: ReadFileArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.is_dir():
        raise ValueError(f"{args.path} is a directory; use list_directory.")
    if is_binary(path):
        return {
            "success": False, "path": ws.rel(path), "binary": True,
            "error": "Binary file detected; use a binary-aware tool instead.",
            **ws.metadata(path),
        }
    text = read_text(path, args.encoding)
    truncated = len(text.encode("utf-8")) > args.max_bytes
    if truncated:
        text = text.encode("utf-8")[: args.max_bytes].decode("utf-8", errors="ignore")
    return {
        "success": True, "path": ws.rel(path), "content": text,
        "lines": len(text.splitlines()), "truncated": truncated,
        "encoding": args.encoding or "auto", **ws.metadata(path),
    }


class ReadFileRangeArgs(ToolArgs):
    path: str
    start_line: int = Field(ge=1, description="1-based first line")
    end_line: Optional[int] = Field(default=None, ge=1, description="Inclusive 1-based last line")
    encoding: Optional[str] = None


@registry.tool(
    name="read_file_range",
    description="Read a specific 1-based line range from a text file.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=ReadFileRangeArgs,
)
async def read_file_range(ctx: ToolContext, args: ReadFileRangeArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if is_binary(path):
        raise ValueError("Binary file detected.")
    text = read_text(path, args.encoding)
    content, start, end = line_range(text, args.start_line, args.end_line)
    total = len(text.splitlines())
    return {"success": True, "path": ws.rel(path), "content": content, "start_line": start, "end_line": end, "total_lines": total}


class ReadMultipleFilesArgs(ToolArgs):
    paths: List[str] = Field(min_length=1, max_length=20)
    max_bytes_per_file: int = Field(default=100_000, ge=1, le=500_000)
    encoding: Optional[str] = None


@registry.tool(
    name="read_multiple_files",
    description="Read several text files in one call. Returns per-file success/errors.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=ReadMultipleFilesArgs,
)
async def read_multiple_files(ctx: ToolContext, args: ReadMultipleFilesArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    files: List[Dict[str, Any]] = []
    for rel in args.paths:
        try:
            path = ws.resolve(rel, must_exist=True)
            _guard_sensitive(ctx, ws, path)
            if path.is_dir():
                raise ValueError("Is a directory")
            if is_binary(path):
                files.append({"path": ws.rel(path), "success": False, "binary": True, "error": "Binary file"})
                continue
            text = read_text(path, args.encoding)
            data = text.encode("utf-8")
            truncated = len(data) > args.max_bytes_per_file
            if truncated:
                text = data[: args.max_bytes_per_file].decode("utf-8", errors="ignore")
            files.append({"path": ws.rel(path), "success": True, "content": text, "truncated": truncated})
        except (WorkspaceError, ValueError, OSError) as exc:
            files.append({"path": rel, "success": False, "error": str(exc)})
    return {"success": True, "files": files, "count": len(files)}


class FileMetadataArgs(ToolArgs):
    path: str


@registry.tool(
    name="get_file_metadata",
    description="Return size, type, modification time and binary status for a workspace path.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=FileMetadataArgs,
)
async def get_file_metadata(ctx: ToolContext, args: FileMetadataArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    return {"success": True, **ws.metadata(path)}


# ---------------------------------------------------------------------------
# Creating
# ---------------------------------------------------------------------------


class CreateFileArgs(ToolArgs):
    path: str
    content: str = ""
    overwrite: bool = Field(default=False, description="Must be true to replace an existing file")
    encoding: str = "utf-8"


@registry.tool(
    name="create_file",
    description="Create a UTF-8 text file, creating parent directories as needed. Refuses accidental overwrites.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=CreateFileArgs,
    modifies_filesystem=True,
)
async def create_file(ctx: ToolContext, args: CreateFileArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path)
    _guard_sensitive(ctx, ws, path)
    if path.exists() and not args.overwrite:
        raise ValueError(f"{ws.rel(path)} already exists; pass overwrite=true to replace it.")
    if path.exists() and path.is_dir():
        raise ValueError(f"{ws.rel(path)} is a directory.")
    existed = path.exists()
    backup = ws.backup(path) if existed else None
    ws.atomic_write(path, args.content, encoding=args.encoding)
    return {"success": True, "path": ws.rel(path), "created": not existed, "overwritten": existed, "backup": backup, **ws.metadata(path), "bytes_written": len(args.content.encode(args.encoding))}


class CreateDirectoryArgs(ToolArgs):
    path: str


@registry.tool(
    name="create_directory",
    description="Create a directory (and parents) inside the workspace.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.LOW,
    input_schema=CreateDirectoryArgs,
    modifies_filesystem=True,
)
async def create_directory(ctx: ToolContext, args: CreateDirectoryArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path)
    _guard_sensitive(ctx, ws, path)
    existed = path.exists()
    path.mkdir(parents=True, exist_ok=True)
    return {"success": True, "path": ws.rel(path), "created": not existed, "metadata": ws.metadata(path)}


class FileSpec(ToolArgs):
    path: str
    content: str = ""


class CreateMultipleFilesArgs(ToolArgs):
    files: List[FileSpec] = Field(min_length=1, max_length=50)
    overwrite: bool = False


@registry.tool(
    name="create_multiple_files",
    description="Create several files atomically as a batch (all inputs validated before writing).",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=CreateMultipleFilesArgs,
    modifies_filesystem=True,
)
async def create_multiple_files(ctx: ToolContext, args: CreateMultipleFilesArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    targets = []
    for spec in args.files:
        path = ws.resolve(spec.path)
        _guard_sensitive(ctx, ws, path)
        if path.exists() and not args.overwrite:
            raise ValueError(f"{ws.rel(path)} already exists; pass overwrite=true to replace it.")
        if path.exists() and path.is_dir():
            raise ValueError(f"{ws.rel(path)} is a directory.")
        targets.append((path, spec.content))
    created = []
    for path, content in targets:
        backup = ws.backup(path) if path.exists() else None
        ws.atomic_write(path, content)
        created.append({"path": ws.rel(path), "backup": backup, **ws.metadata(path)})
    return {"success": True, "files": created, "count": len(created)}


# ---------------------------------------------------------------------------
# Editing
# ---------------------------------------------------------------------------


class EditFileArgs(ToolArgs):
    path: str
    old_text: str = Field(min_length=1, description="Exact text to find")
    new_text: str = ""
    replace_all: bool = False
    expected_replacements: Optional[int] = Field(default=None, ge=1)


def _exact_edit(text: str, old: str, new: str, replace_all: bool, expected: Optional[int]) -> tuple[str, int]:
    count = text.count(old)
    if count == 0:
        raise ValueError("old_text was not found; file was not modified.")
    if expected is not None and count != expected:
        raise ValueError(f"Expected {expected} match(es), found {count}; file was not modified.")
    if count > 1 and not replace_all and expected is None:
        raise ValueError(f"old_text is ambiguous ({count} matches). Provide more context, replace_all=true, or expected_replacements.")
    replacements = count if replace_all else 1
    updated = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    return updated, replacements


@registry.tool(
    name="edit_file",
    description="Make an exact-match edit to a text file. Detects missing/ambiguous matches, backs up and writes atomically.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=EditFileArgs,
    modifies_filesystem=True,
)
async def edit_file(ctx: ToolContext, args: EditFileArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.is_dir() or is_binary(path):
        raise ValueError("edit_file only supports text files.")
    text = read_text(path)
    updated, replacements = _exact_edit(text, args.old_text, args.new_text, args.replace_all, args.expected_replacements)
    if updated == text:
        return {"success": True, "path": ws.rel(path), "replacements": 0, "changed": False}
    backup = ws.backup(path)
    ws.atomic_write(path, updated)
    return {"success": True, "path": ws.rel(path), "replacements": replacements, "changed": True, "backup": backup, "bytes_before": len(text.encode()), "bytes_after": len(updated.encode())}


class ReplaceTextArgs(EditFileArgs):
    pass


@registry.tool(
    name="replace_text",
    description="Replace exact text in a file; alias of edit_file with ambiguity checks.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=ReplaceTextArgs,
    modifies_filesystem=True,
)
async def replace_text(ctx: ToolContext, args: ReplaceTextArgs) -> Dict[str, Any]:
    return await edit_file(ctx, args)


class InsertTextArgs(ToolArgs):
    path: str
    line: int = Field(ge=1, description="1-based line to insert before; line_count+1 appends")
    text: str
    encoding: str = "utf-8"


@registry.tool(
    name="insert_text",
    description="Insert text before a 1-based line number, preserving existing content.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=InsertTextArgs,
    modifies_filesystem=True,
)
async def insert_text(ctx: ToolContext, args: InsertTextArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    text = read_text(path, args.encoding)
    lines = text.splitlines(keepends=True)
    if args.line > len(lines) + 1:
        raise ValueError(f"line {args.line} is past end of file ({len(lines)} lines).")
    insertion = args.text if args.text.endswith("\n") else args.text + "\n"
    lines.insert(args.line - 1, insertion)
    backup = ws.backup(path)
    ws.atomic_write(path, "".join(lines), encoding=args.encoding)
    return {"success": True, "path": ws.rel(path), "inserted_at": args.line, "backup": backup}


class DeleteTextRangeArgs(ToolArgs):
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    expected_text: Optional[str] = Field(default=None, description="Optional safety check of the removed text")


@registry.tool(
    name="delete_text_range",
    description="Delete an inclusive 1-based line range from a text file, with an optional expected-text guard.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=DeleteTextRangeArgs,
    modifies_filesystem=True,
)
async def delete_text_range(ctx: ToolContext, args: DeleteTextRangeArgs) -> Dict[str, Any]:
    if args.end_line < args.start_line:
        raise ValueError("end_line must be >= start_line.")
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    lines = read_text(path).splitlines(keepends=True)
    removed = "".join(lines[args.start_line - 1:args.end_line])
    if args.expected_text is not None and removed != args.expected_text:
        raise ValueError("The lines to delete do not match expected_text; file was not modified.")
    backup = ws.backup(path)
    ws.atomic_write(path, "".join(lines[:args.start_line - 1] + lines[args.end_line:]))
    return {"success": True, "path": ws.rel(path), "deleted_lines": args.end_line - args.start_line + 1, "backup": backup}


def apply_unified_diff(original: str, diff: str) -> tuple[str, int, int]:
    """Apply a single-file unified diff; raises before writing on mismatch."""
    old_lines = original.splitlines(keepends=True)
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    result: List[str] = []
    cursor = 0
    added = removed = 0
    hunk_re = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
    lines = diff.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        if not lines[i].startswith("@@"):
            i += 1
            continue
        match = hunk_re.match(lines[i])
        if not match:
            raise ValueError(f"Malformed hunk header: {lines[i].strip()}")
        old_start = int(match.group(1))
        i += 1
        target_index = max(0, old_start - 1)
        if target_index < cursor:
            raise ValueError("Overlapping or out-of-order hunks.")
        result.extend(old_lines[cursor:target_index])
        cursor = target_index
        while i < len(lines) and not lines[i].startswith("@@") and not lines[i].startswith("--- "):
            line = lines[i]
            if line.startswith("\\ No newline"):
                i += 1
                continue
            if line.startswith(" "):
                expected = line[1:]
                actual = old_lines[cursor] if cursor < len(old_lines) else None
                if actual != expected:
                    raise ValueError(f"Context mismatch at line {cursor + 1}: expected {expected!r}, found {actual!r}")
                result.append(actual)
                cursor += 1
            elif line.startswith("-"):
                expected = line[1:]
                actual = old_lines[cursor] if cursor < len(old_lines) else None
                if actual != expected:
                    raise ValueError(f"Removal mismatch at line {cursor + 1}: expected {expected!r}, found {actual!r}")
                cursor += 1
                removed += 1
            elif line.startswith("+"):
                result.append(line[1:])
                added += 1
            elif line.strip() == "":
                # Tolerate an empty separator line between hunks.
                pass
            else:
                raise ValueError(f"Unexpected diff line: {line.rstrip()!r}")
            i += 1
    if cursor == 0 and not result and diff.strip():
        raise ValueError("No applicable hunks found in diff.")
    result.extend(old_lines[cursor:])
    return "".join(result), added, removed


class ApplyPatchArgs(ToolArgs):
    path: str
    diff: str = Field(min_length=1, description="Unified diff for this file (@@ hunks)")


@registry.tool(
    name="apply_patch",
    description="Validate and apply a unified diff to a workspace file. Aborts on any context mismatch and creates a backup.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=ApplyPatchArgs,
    modifies_filesystem=True,
)
async def apply_patch(ctx: ToolContext, args: ApplyPatchArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path.is_dir() or is_binary(path):
        raise ValueError("apply_patch only supports text files.")
    original = read_text(path)
    updated, added, removed = apply_unified_diff(original, args.diff)
    backup = ws.backup(path)
    ws.atomic_write(path, updated)
    return {"success": True, "path": ws.rel(path), "lines_added": added, "lines_removed": removed, "backup": backup}


# ---------------------------------------------------------------------------
# Moving / deleting
# ---------------------------------------------------------------------------


class RenameFileArgs(ToolArgs):
    source: str
    destination: str
    overwrite: bool = False


def _move(ws: Workspace, args: RenameFileArgs) -> Dict[str, Any]:
    source = ws.resolve(args.source, must_exist=True)
    destination = ws.resolve(args.destination)
    if source == ws.root or destination == ws.root:
        raise ValueError("Refusing to move the workspace root.")
    if destination.exists() and not args.overwrite:
        raise ValueError(f"{ws.rel(destination)} already exists; pass overwrite=true to replace it.")
    if destination.exists() and destination.is_dir():
        raise ValueError("Destination is a directory.")
    backup = ws.backup(destination) if destination.exists() else None
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(destination))
    return {"success": True, "source": ws.rel(source), "destination": ws.rel(destination), "backup": backup}


@registry.tool(
    name="rename_file",
    description="Rename a file or directory inside the workspace; refuses to overwrite unless explicitly told to.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=RenameFileArgs,
    modifies_filesystem=True,
)
async def rename_file(ctx: ToolContext, args: RenameFileArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    _guard_sensitive(ctx, ws, ws.resolve(args.source, must_exist=True))
    _guard_sensitive(ctx, ws, ws.resolve(args.destination))
    return _move(ws, args)


@registry.tool(
    name="move_file",
    description="Move a file or directory inside the workspace (rename across directories).",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=RenameFileArgs,
    modifies_filesystem=True,
)
async def move_file(ctx: ToolContext, args: RenameFileArgs) -> Dict[str, Any]:
    return await rename_file(ctx, args)


class CopyFileArgs(ToolArgs):
    source: str
    destination: str
    overwrite: bool = False


@registry.tool(
    name="copy_file",
    description="Copy a file or directory inside the workspace.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_W,
    risk=RiskLevel.MEDIUM,
    input_schema=CopyFileArgs,
    modifies_filesystem=True,
)
async def copy_file(ctx: ToolContext, args: CopyFileArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    source = ws.resolve(args.source, must_exist=True)
    destination = ws.resolve(args.destination)
    _guard_sensitive(ctx, ws, source)
    _guard_sensitive(ctx, ws, destination)
    if destination.exists() and not args.overwrite:
        raise ValueError(f"{ws.rel(destination)} already exists; pass overwrite=true to replace it.")
    if destination.exists():
        if destination.is_dir():
            shutil.rmtree(destination)
        else:
            destination.unlink()
    destination.parent.mkdir(parents=True, exist_ok=True)
    ws.copy(source, destination)
    return {"success": True, "source": ws.rel(source), "destination": ws.rel(destination), "metadata": ws.metadata(destination)}


class DeleteFileArgs(ToolArgs):
    path: str
    recursive: bool = Field(default=False, description="Required to delete a non-empty directory")


@registry.tool(
    name="delete_file",
    description="Delete a file or empty directory after creating a restore backup. Requires approval.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_D,
    risk=RiskLevel.HIGH,
    input_schema=DeleteFileArgs,
    modifies_filesystem=True,
)
async def delete_file(ctx: ToolContext, args: DeleteFileArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    path = ws.resolve(args.path, must_exist=True)
    _guard_sensitive(ctx, ws, path)
    if path == ws.root:
        raise ValueError("Refusing to delete the workspace root.")
    stamp = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    backup_root = ws.root / ".cyphenquial" / "backups" / stamp
    backup_path = backup_root / path.relative_to(ws.root)
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir():
        if any(path.iterdir()) and not args.recursive:
            raise ValueError("Directory is not empty; pass recursive=true to delete it.")
        shutil.copytree(path, backup_path)
        shutil.rmtree(path)
    else:
        shutil.copy2(path, backup_path)
        path.unlink()
    return {"success": True, "path": ws.rel(path), "backup": ws.rel(backup_path), "was_directory": backup_path.is_dir()}


# ---------------------------------------------------------------------------
# Directory exploration
# ---------------------------------------------------------------------------


class ListDirectoryArgs(ToolArgs):
    path: str = "."
    include_hidden: bool = False


@registry.tool(
    name="list_directory",
    description="List files and folders directly inside a workspace directory.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=ListDirectoryArgs,
)
async def list_directory(ctx: ToolContext, args: ListDirectoryArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    if not base.is_dir():
        raise ValueError(f"{args.path} is not a directory.")
    entries = []
    for child in sorted(base.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
        if child.name.startswith(".") and not args.include_hidden:
            continue
        if ws.is_ignored(child) and not args.include_hidden:
            continue
        if child.is_symlink():
            entries.append({"name": child.name, "path": ws.rel(child), "type": "symlink"})
            continue
        entries.append({
            "name": child.name,
            "path": ws.rel(child),
            "type": "directory" if child.is_dir() else "file",
            "size_bytes": child.stat().st_size if child.is_file() else None,
        })
    return {"success": True, "path": ws.rel(base), "entries": entries, "count": len(entries)}


class TreeArgs(ToolArgs):
    path: str = "."
    max_depth: int = Field(default=4, ge=1, le=10)
    max_entries: int = Field(default=1000, ge=1, le=5000)
    extra_ignores: List[str] = Field(default_factory=list)


@registry.tool(
    name="recursive_directory_tree",
    description="Return a bounded recursive tree of the workspace, respecting ignores.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=TreeArgs,
)
async def recursive_directory_tree(ctx: ToolContext, args: TreeArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    if not base.is_dir():
        raise ValueError(f"{args.path} is not a directory.")
    entries: List[str] = []
    truncated = False

    def walk(directory: Path, depth: int) -> None:
        nonlocal truncated
        if len(entries) >= args.max_entries:
            truncated = True
            return
        try:
            children = sorted(directory.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        except OSError:
            return
        for child in children:
            if len(entries) >= args.max_entries:
                truncated = True
                return
            if ws.is_ignored(child, args.extra_ignores) or child.is_symlink():
                continue
            rel = ws.rel(child)
            entries.append(rel + ("/" if child.is_dir() else ""))
            if child.is_dir() and depth < args.max_depth:
                walk(child, depth + 1)

    walk(base, 1)
    return {"success": True, "path": ws.rel(base), "entries": entries, "truncated": truncated, "count": len(entries)}


class SearchFilesArgs(ToolArgs):
    query: str = Field(min_length=1)
    path: str = "."
    regex: bool = False
    case_sensitive: bool = False
    include: Optional[str] = Field(default=None, description="Optional glob filter, e.g. *.py")
    max_results: int = Field(default=100, ge=1, le=500)
    context_lines: int = Field(default=0, ge=0, le=3)


@registry.tool(
    name="search_files",
    description="Search text files in the workspace for literal or regex matches, returning path/line/snippet.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=SearchFilesArgs,
)
async def search_files(ctx: ToolContext, args: SearchFilesArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    try:
        flags = 0 if args.case_sensitive else re.IGNORECASE
        pattern = re.compile(args.query if args.regex else re.escape(args.query), flags)
    except re.error as exc:
        raise ValueError(f"Invalid regex: {exc}") from exc
    results: List[Dict[str, Any]] = []
    truncated = False
    for path in ws.walk(ws.rel(base), max_files=5000):
        if args.include and not fnmatch.fnmatch(path.name, args.include) and not fnmatch.fnmatch(ws.rel(path), args.include):
            continue
        if is_binary(path):
            continue
        try:
            text = read_text(path)
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                results.append({"path": ws.rel(path), "line": number, "snippet": line.strip()[:240]})
                if len(results) >= args.max_results:
                    truncated = True
                    break
        if truncated:
            break
    return {"success": True, "query": args.query, "results": results, "count": len(results), "truncated": truncated}


class FindFilesByNameArgs(ToolArgs):
    pattern: str = Field(min_length=1, description="Glob or substring to match against file/dir names")
    path: str = "."
    max_results: int = Field(default=200, ge=1, le=1000)


@registry.tool(
    name="find_files_by_name",
    description="Find files and directories by name glob or substring.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=FindFilesByNameArgs,
)
async def find_files_by_name(ctx: ToolContext, args: FindFilesByNameArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    matches: List[str] = []
    pattern = args.pattern.lower()
    for path in ws.walk(ws.rel(base), max_files=10000):
        name = path.name.lower()
        if fnmatch.fnmatch(name, pattern) or pattern in name:
            matches.append(ws.rel(path))
            if len(matches) >= args.max_results:
                break
    return {"success": True, "pattern": args.pattern, "matches": matches, "count": len(matches), "truncated": len(matches) >= args.max_results}


class FindFilesByExtensionArgs(ToolArgs):
    extensions: List[str] = Field(min_length=1, description="Extensions without dot, e.g. ['py', 'ts']")
    path: str = "."
    max_results: int = Field(default=300, ge=1, le=1000)


@registry.tool(
    name="find_files_by_extension",
    description="Find workspace files matching one or more extensions.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=FindFilesByExtensionArgs,
)
async def find_files_by_extension(ctx: ToolContext, args: FindFilesByExtensionArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    exts = {ext.lower().lstrip(".") for ext in args.extensions}
    matches: List[str] = []
    for path in ws.walk(ws.rel(base), max_files=10000):
        if path.suffix.lower().lstrip(".") in exts:
            matches.append(ws.rel(path))
            if len(matches) >= args.max_results:
                break
    return {"success": True, "extensions": sorted(exts), "matches": matches, "count": len(matches), "truncated": len(matches) >= args.max_results}


class WorkspaceStructureArgs(ToolArgs):
    path: str = "."
    max_depth: int = Field(default=3, ge=1, le=8)


@registry.tool(
    name="get_workspace_structure",
    description="Summarize top-level workspace structure, language counts and notable config files.",
    category=ToolCategory.FILESYSTEM,
    permissions=FS_R,
    risk=RiskLevel.LOW,
    input_schema=WorkspaceStructureArgs,
)
async def get_workspace_structure(ctx: ToolContext, args: WorkspaceStructureArgs) -> Dict[str, Any]:
    ws = _ws(ctx)
    base = ws.resolve(args.path, must_exist=True)
    files = list(ws.walk(ws.rel(base), max_files=5000))
    by_ext: Dict[str, int] = {}
    by_dir: Dict[str, int] = {}
    for path in files:
        ext = path.suffix.lower() or "(none)"
        by_ext[ext] = by_ext.get(ext, 0) + 1
        top = path.relative_to(base).parts[0] if len(path.relative_to(base).parts) > 1 else "."
        by_dir[top] = by_dir.get(top, 0) + 1
    return {
        "success": True,
        "path": ws.rel(base),
        "file_count": len(files),
        "languages_by_extension": dict(sorted(by_ext.items(), key=lambda item: -item[1])[:20]),
        "top_level": dict(sorted(by_dir.items(), key=lambda item: -item[1])),
        "config_files": [ws.rel(path) for path in files if path.name in {"package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod", "tsconfig.json", "vite.config.ts", "Dockerfile", "docker-compose.yml", "Makefile", "README.md"}],
        "sample_files": [ws.rel(path) for path in files[:80]],
    }
