"""Docker-backed command execution sandbox.

Host commands are never executed by terminal tools. Commands run in a
short-lived container with only the workspace mounted, dropped capabilities,
resource limits, and no network unless explicitly enabled after approval.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from .policy import sanitize_env

MAX_CAPTURE_CHARS = 64_000


@dataclass
class SandboxResult:
    success: bool
    exit_code: Optional[int]
    stdout: str
    stderr: str
    timed_out: bool = False
    truncated: bool = False
    command: str = ""
    image: str = ""
    duration_ms: int = 0
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "timed_out": self.timed_out,
            "truncated": self.truncated,
            "command": self.command,
            "image": self.image,
            "duration_ms": self.duration_ms,
            "error": self.error,
        }


def detect_sandbox_image(workspace: Path) -> str:
    override = os.getenv("CYPHENQUIAL_SANDBOX_IMAGE")
    if override:
        return override
    config = workspace / ".cyphenquial.json"
    if config.is_file():
        try:
            data = json.loads(config.read_text(encoding="utf-8"))
            if isinstance(data.get("sandbox_image"), str):
                return data["sandbox_image"]
        except (OSError, ValueError):
            pass
    package_json = workspace / "package.json"
    if package_json.is_file():
        try:
            pkg = json.loads(package_json.read_text(encoding="utf-8"))
            deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
            if "next" in deps or "react" in deps:
                return os.getenv("CYPHENQUIAL_NODE_IMAGE", "node:22-slim")
            return os.getenv("CYPHENQUIAL_NODE_IMAGE", "node:22-slim")
        except (OSError, ValueError):
            pass
    return os.getenv("CYPHENQUIAL_PYTHON_IMAGE", "python:3.12-slim")


def _truncate(text: str) -> tuple[str, bool]:
    if len(text) <= MAX_CAPTURE_CHARS:
        return text, False
    return text[:MAX_CAPTURE_CHARS] + "\n… [output truncated]", True


class DockerSandbox:
    def __init__(self, audit: Any = None):
        self.audit = audit
        self._docker = shutil.which("docker")

    async def available(self) -> bool:
        if not self._docker:
            return False
        try:
            proc = await asyncio.create_subprocess_exec(
                self._docker, "info", "--format", "{{.ServerVersion}}",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            await asyncio.wait_for(proc.communicate(), timeout=5)
            return proc.returncode == 0
        except (OSError, asyncio.TimeoutError):
            return False

    async def image_exists(self, image: str) -> bool:
        if not self._docker:
            return False
        proc = await asyncio.create_subprocess_exec(
            self._docker, "image", "inspect", image,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()
        return proc.returncode == 0

    async def ensure_image(self, image: str, timeout: float = 180.0) -> Optional[str]:
        if not self._docker:
            return "Docker is not installed or not on PATH."
        if await self.image_exists(image):
            return None
        try:
            proc = await asyncio.create_subprocess_exec(
                self._docker, "pull", image,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            if proc.returncode != 0:
                return f"Could not pull sandbox image {image}: {stderr.decode()[-400:]}"
            return None
        except asyncio.TimeoutError:
            return f"Timed out pulling sandbox image {image}."
        except OSError as exc:
            return f"Docker error: {exc}"

    async def run(
        self,
        *,
        workspace: Path,
        command: str,
        cwd: str = ".",
        timeout: float = 30.0,
        network: bool = False,
        env: Optional[Dict[str, Any]] = None,
        image: Optional[str] = None,
        args: Optional[List[str]] = None,
    ) -> SandboxResult:
        started = asyncio.get_event_loop().time()
        image = image or detect_sandbox_image(workspace)
        if not self._docker:
            return SandboxResult(
                success=False, exit_code=None, stdout="", stderr="",
                command=command, image=image, error="Docker is not available.",
                duration_ms=int((asyncio.get_event_loop().time() - started) * 1000),
            )

        workdir = workspace.resolve()
        try:
            raw_cwd = Path(cwd or ".")
            target = raw_cwd if raw_cwd.is_absolute() else (workdir / raw_cwd)
            target = target.resolve()
            if not target.is_relative_to(workdir):
                return SandboxResult(
                    success=False, exit_code=None, stdout="", stderr="",
                    command=command, image=image, error="cwd escapes the workspace.",
                    duration_ms=0,
                )
            container_cwd = "/workspace" + ("/" + str(target.relative_to(workdir)) if target != workdir else "")
        except OSError as exc:
            return SandboxResult(
                success=False, exit_code=None, stdout="", stderr="",
                command=command, image=image, error=str(exc), duration_ms=0,
            )

        name = f"cq-{uuid.uuid4().hex[:12]}"
        docker_args: List[str] = [
            self._docker, "run", "--rm", "--name", name,
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--pids-limit", "256",
            "--memory", os.getenv("CYPHENQUIAL_SANDBOX_MEMORY", "1g"),
            "--cpus", os.getenv("CYPHENQUIAL_SANDBOX_CPUS", "1"),
            "--network", "bridge" if network else "none",
            "-v", f"{workdir}:/workspace",
            "-w", container_cwd,
            "-e", "HOME=/tmp",
            "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-e", "CI=1",
        ]
        if network:
            docker_args += ["-e", "PIP_DISABLE_PIP_VERSION_CHECK=1"]
        for key, value in sanitize_env(env or {}).items():
            docker_args += ["-e", f"{key}={value}"]
        docker_args.append(image)
        if args is not None:
            docker_args += args
        else:
            docker_args += ["/bin/sh", "-lc", command]

        if self.audit:
            self.audit.log("sandbox.start", {
                "command": command,
                "cwd": container_cwd,
                "network": network,
                "image": image,
            })

        proc: Optional[asyncio.subprocess.Process] = None
        stdout = b""
        stderr = b""
        timed_out = False
        try:
            proc = await asyncio.create_subprocess_exec(
                *docker_args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={"PATH": os.getenv("PATH", ""), "HOME": os.getenv("HOME", "")},
            )
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            except asyncio.TimeoutError:
                timed_out = True
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                # Make sure the container itself is stopped as well.
                killer = await asyncio.create_subprocess_exec(
                    self._docker, "rm", "-f", name,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                )
                try:
                    await asyncio.wait_for(killer.wait(), timeout=5)
                except asyncio.TimeoutError:
                    killer.kill()
                try:
                    stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=2)
                except (asyncio.TimeoutError, ProcessLookupError):
                    pass
                stderr += f"\nCommand timed out after {timeout:.0f}s.".encode()
        except OSError as exc:
            stderr += str(exc).encode()
        elapsed = int((asyncio.get_event_loop().time() - started) * 1000)

        out_text, out_trunc = _truncate(stdout.decode("utf-8", errors="replace"))
        err_text, err_trunc = _truncate(stderr.decode("utf-8", errors="replace"))
        exit_code = None if timed_out or proc is None else proc.returncode
        success = exit_code == 0 and not timed_out
        result = SandboxResult(
            success=success,
            exit_code=exit_code,
            stdout=out_text,
            stderr=err_text,
            timed_out=timed_out,
            truncated=out_trunc or err_trunc,
            command=command,
            image=image,
            duration_ms=elapsed,
            error=("Command timed out." if timed_out else (None if success else f"Exited with code {exit_code}")),
        )
        if self.audit:
            self.audit.log("sandbox.finish", {
                "command": command, "exit_code": exit_code, "timed_out": timed_out,
                "duration_ms": elapsed, "network": network,
            })
        return result

    # -- long running project containers ----------------------------------
    async def start_service(
        self,
        *,
        workspace: Path,
        command: str,
        cwd: str = ".",
        image: Optional[str] = None,
        port: Optional[int] = None,
        network: bool = False,
    ) -> Dict[str, Any]:
        image = image or detect_sandbox_image(workspace)
        name = f"cq-project-{uuid.uuid4().hex[:10]}"
        workdir = workspace.resolve()
        target = (workdir / cwd).resolve()
        if not target.is_relative_to(workdir):
            return {"success": False, "error": "cwd escapes workspace"}
        container_cwd = "/workspace" + ("/" + str(target.relative_to(workdir)) if target != workdir else "")
        docker_args = [
            self._docker, "run", "-d", "--name", name,
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--pids-limit", "256", "--memory", "1g", "--cpus", "1",
            "--network", "bridge",
            "-v", f"{workdir}:/workspace", "-w", container_cwd,
            "-e", "HOME=/tmp",
        ]
        if port:
            docker_args += ["-p", f"127.0.0.1:{port}:{port}"]
        docker_args += [image, "/bin/sh", "-lc", command]
        proc = await asyncio.create_subprocess_exec(
            *docker_args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await proc.communicate()
        if proc.returncode != 0:
            return {"success": False, "error": err.decode("utf-8", "replace")[-2000:]}
        return {"success": True, "container_id": out.decode().strip(), "container_name": name, "url": f"http://127.0.0.1:{port}" if port else None}

    async def stop_service(self, container_name: str) -> Dict[str, Any]:
        if not container_name.startswith("cq-project-"):
            return {"success": False, "error": "Refusing to stop a container not managed by Cyphenquial."}
        proc = await asyncio.create_subprocess_exec(
            self._docker, "rm", "-f", container_name,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await proc.communicate()
        return {"success": proc.returncode == 0, "output": out.decode().strip(), "error": err.decode().strip() or None}

    async def service_logs(self, container_name: str, tail: int = 200) -> Dict[str, Any]:
        if not container_name.startswith("cq-project-"):
            return {"success": False, "error": "Refusing to read logs for a container not managed by Cyphenquial."}
        proc = await asyncio.create_subprocess_exec(
            self._docker, "logs", "--tail", str(tail), container_name,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await proc.communicate()
        return {"success": proc.returncode == 0, "logs": _truncate(out.decode("utf-8", "replace"))[0]}
