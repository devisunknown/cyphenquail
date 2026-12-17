"""Workspace-scoped filesystem helpers with path/symlink containment."""
from __future__ import annotations

import fnmatch
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator, List, Optional, Tuple

DEFAULT_IGNORES = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".next",
    ".nuxt",
    "dist",
    "build",
    "coverage",
    "target",
    ".cyphenquial",
    ".tox",
    ".idea",
    ".vscode",
    "vendor",
}

BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
    ".tar", ".tgz", ".7z", ".rar", ".exe", ".dll", ".so", ".dylib", ".bin",
    ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".mov", ".avi", ".wav",
    ".docx", ".xlsx", ".pptx", ".sqlite", ".db", ".pyc", ".class", ".jar",
    ".lockb",
}

TEXT_LIMIT = 512 * 1024  # default max bytes returned by read_file


class WorkspaceError(ValueError):
    """Raised for unsafe or invalid workspace operations."""


@dataclass
class Workspace:
    root: Path

    @classmethod
    def open(cls, root: str | Path) -> "Workspace":
        path = Path(root).expanduser().resolve()
        if not path.exists() or not path.is_dir():
            raise WorkspaceError(f"Workspace does not exist or is not a directory: {root}")
        return cls(root=path)

    # -- path handling -----------------------------------------------------
    def resolve(self, relative: str | Path = ".", must_exist: bool = False) -> Path:
        raw = str(relative).strip() or "."
        candidate = Path(raw)
        if candidate.is_absolute():
            target = candidate
        else:
            target = self.root / candidate
        try:
            resolved = target.expanduser().resolve(strict=must_exist)
        except FileNotFoundError as exc:
            raise WorkspaceError(f"Path does not exist: {relative}") from exc
        if not self._inside(resolved):
            raise WorkspaceError(
                f"Path escapes the permitted workspace: {relative}"
            )
        return resolved

    def _inside(self, path: Path) -> bool:
        try:
            path.relative_to(self.root)
            return True
        except ValueError:
            return False

    def rel(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.root)).replace(os.sep, "/")
        except ValueError:
            return str(path)

    # -- ignore handling ---------------------------------------------------
    def _gitignore_patterns(self) -> List[str]:
        patterns: List[str] = []
        gitignore = self.root / ".gitignore"
        if gitignore.is_file():
            try:
                for line in gitignore.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if line and not line.startswith("#") and not line.startswith("!"):
                        patterns.append(line.rstrip("/"))
            except OSError:
                pass
        return patterns

    def is_ignored(self, path: Path, extra: Iterable[str] = ()) -> bool:
        try:
            rel_parts = path.relative_to(self.root).parts
        except ValueError:
            return True
        ignored_names = DEFAULT_IGNORES | set(extra)
        if any(part in ignored_names for part in rel_parts):
            return True
        rel = "/".join(rel_parts)
        for pattern in self._gitignore_patterns():
            pat = pattern.lstrip("/")
            if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(path.name, pat):
                return True
            if pat.endswith("/**") and rel.startswith(pat[:-3]):
                return True
            if fnmatch.fnmatch(rel, f"{pat}/**"):
                return True
        return False

    def walk(self, start: str = ".", max_files: int = 5000, extra_ignores: Iterable[str] = ()) -> Iterator[Path]:
        base = self.resolve(start)
        if base.is_file():
            yield base
            return
        count = 0
        for dirpath, dirnames, filenames in os.walk(base):
            current = Path(dirpath)
            dirnames[:] = sorted(
                name for name in dirnames
                if not self.is_ignored(current / name, extra_ignores)
                and not (current / name).is_symlink()
            )
            for name in sorted(filenames):
                path = current / name
                if path.is_symlink() or self.is_ignored(path, extra_ignores):
                    continue
                yield path
                count += 1
                if count >= max_files:
                    return

    # -- metadata ----------------------------------------------------------
    def metadata(self, path: Path) -> dict:
        stat = path.stat()
        return {
            "path": self.rel(path),
            "name": path.name,
            "type": "directory" if path.is_dir() else "file",
            "size_bytes": stat.st_size if path.is_file() else None,
            "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            "is_binary": is_binary(path) if path.is_file() else False,
        }

    # -- writes ------------------------------------------------------------
    def backup(self, path: Path) -> Optional[str]:
        if not path.exists() or not path.is_file():
            return None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        backup_root = self.root / ".cyphenquial" / "backups" / stamp
        destination = backup_root / path.relative_to(self.root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        return self.rel(destination)

    def atomic_write(self, path: Path, data: str | bytes, encoding: str = "utf-8") -> None:
        if not self._inside(path):
            raise WorkspaceError(f"Path escapes workspace: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        binary = isinstance(data, bytes)
        fd, tmp_name = tempfile.mkstemp(prefix=".cyphen-", dir=str(path.parent))
        try:
            mode = "wb" if binary else "w"
            kwargs = {} if binary else {"encoding": encoding, "newline": ""}
            with os.fdopen(fd, mode, **kwargs) as handle:  # type: ignore[arg-type]
                handle.write(data)  # type: ignore[arg-type]
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def copy(self, source: Path, destination: Path) -> None:
        if source.is_dir():
            shutil.copytree(source, destination, dirs_exist_ok=False)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)


def is_binary(path: Path) -> bool:
    if path.suffix.lower() in BINARY_SUFFIXES:
        return True
    try:
        with path.open("rb") as handle:
            chunk = handle.read(8192)
    except OSError:
        return False
    if b"\x00" in chunk:
        return True
    try:
        chunk.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def read_text(path: Path, encoding: Optional[str] = None) -> str:
    if encoding:
        return path.read_text(encoding=encoding, errors="replace")
    raw = path.read_bytes()
    for candidate in ("utf-8", "utf-8-sig", "utf-16"):
        try:
            return raw.decode(candidate)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def line_range(text: str, start_line: int, end_line: Optional[int]) -> Tuple[str, int, int]:
    lines = text.splitlines()
    total = len(lines)
    start = max(1, start_line)
    end = min(total, end_line or total)
    if start > total:
        return "", start, end
    return "\n".join(lines[start - 1:end]), start, end
