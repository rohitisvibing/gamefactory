"""Isolated execution of generated code (type-checking, builds, unit tests, browser playtests).

docker mode (default): one throw-away container per run.
  * workspace copied in with `put_archive` (no host bind mounts -> works from inside a worker container)
  * network disabled unless explicitly requested, CPU / memory / PID limits, all capabilities
    dropped, no-new-privileges, non-root user, hard wall-clock timeout
  * selected output paths are copied back with `get_archive`

local mode: subprocess in a temporary copy of the workspace with a timeout. Intended ONLY for
development machines without Docker; it is NOT an isolation boundary and is reported as such.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from gameforge.config import get_settings

SANDBOX_UID = 1001


@dataclass
class SandboxResult:
    exit_code: int
    stdout: str
    duration_s: float
    timed_out: bool
    mode: str
    isolation: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


def _tar_dir(src: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for path in sorted(src.rglob("*")):
            if "node_modules" in path.parts:
                continue
            arc = str(path.relative_to(src))
            info = tar.gettarinfo(str(path), arcname=arc)
            info.uid = info.gid = SANDBOX_UID
            info.uname = info.gname = "pwuser"
            if path.is_file() and not path.is_symlink():
                with open(path, "rb") as f:
                    tar.addfile(info, f)
            elif path.is_dir():
                tar.addfile(info)
    return buf.getvalue()


def _safe_extract(data: bytes, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for m in tar.getmembers():
            target = (dest / m.name).resolve()
            if not str(target).startswith(str(dest.resolve())) or m.issym() or m.islnk():
                continue  # refuse path traversal and links from untrusted output
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif m.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                f = tar.extractfile(m)
                if f:
                    target.write_bytes(f.read())


class Sandbox:
    def __init__(self) -> None:
        self.s = get_settings()
        self.mode = self.s.sandbox_mode

    def describe(self) -> dict:
        if self.mode == "docker":
            return {"mode": "docker", "image": self.s.sandbox_image, "cpus": self.s.sandbox_cpus,
                    "memory": self.s.sandbox_memory, "network": "none (default)", "user": "pwuser (uid 1001)",
                    "capabilities": "all dropped", "isolated": True}
        return {"mode": "local", "isolated": False, "warning": "local subprocess mode is not an isolation boundary"}

    def available(self) -> tuple[bool, str]:
        if self.mode != "docker":
            return True, "local mode"
        try:
            import docker

            c = docker.from_env()
            c.images.get(self.s.sandbox_image)
            return True, "ok"
        except Exception as exc:  # noqa: BLE001
            return False, f"sandbox unavailable: {exc}"

    def prune_orphans(self, max_age_s: int = 3600) -> int:
        """Remove sandbox containers left behind by crashed workers (exited, or running past max age)."""
        if self.mode != "docker":
            return 0
        import datetime as dt

        import docker

        removed = 0
        try:
            client = docker.from_env()
            for c in client.containers.list(all=True, filters={"label": "gameforge.sandbox=1"}):
                started = c.attrs.get("State", {}).get("StartedAt", "")[:19]
                age = (dt.datetime.utcnow() - dt.datetime.fromisoformat(started)).total_seconds() if started else 0
                if c.status in ("exited", "created", "dead") and age > 120 or age > max_age_s:
                    c.remove(force=True)
                    removed += 1
        except Exception:  # noqa: BLE001
            pass
        return removed

    def run(self, workspace: Path, script: str, *, collect: list[str] | None = None, out_dir: Path | None = None,
            network: bool = False, timeout: int | None = None, env: dict[str, str] | None = None) -> SandboxResult:
        timeout = timeout or self.s.sandbox_timeout_seconds
        wrapped = f'set -e; ln -sfn "$GAMEFORGE_DEPS/node_modules" node_modules; {script}'
        if self.mode == "docker":
            return self._run_docker(workspace, wrapped, collect or [], out_dir, network, timeout, env or {})
        return self._run_local(workspace, wrapped, collect or [], out_dir, timeout, env or {})

    # ------------------------------------------------------------------ docker
    def _run_docker(self, workspace, script, collect, out_dir, network, timeout, env) -> SandboxResult:
        import docker
        from requests.exceptions import ConnectionError as ReqConnErr
        from requests.exceptions import ReadTimeout

        client = docker.from_env(timeout=timeout + 30)
        start = time.monotonic()
        container = client.containers.create(
            self.s.sandbox_image,
            command=["bash", "-lc", script],
            working_dir="/work",
            user="pwuser",
            environment={"CI": "1", **env},
            network_mode="bridge" if network else "none",
            nano_cpus=int(self.s.sandbox_cpus * 1e9),
            mem_limit=self.s.sandbox_memory,
            pids_limit=1024,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges"],
            shm_size="512m",
            labels={"gameforge.sandbox": "1", "gameforge.timeout": str(timeout)},
        )
        timed_out = False
        try:
            container.put_archive("/work", _tar_dir(workspace))
            container.start()
            try:
                res = container.wait(timeout=timeout)
                code = int(res.get("StatusCode", 1))
            except (ReadTimeout, ReqConnErr):
                timed_out = True
                code = 124
                try:
                    container.kill()
                except Exception:  # noqa: BLE001
                    pass
            logs = container.logs(stdout=True, stderr=True).decode("utf-8", "replace")
            if out_dir is not None:
                for p in collect:
                    try:
                        stream, _ = container.get_archive(f"/work/{p}")
                        data = b"".join(stream)
                        _safe_extract(data, out_dir)
                    except Exception:  # noqa: BLE001  (path may legitimately not exist on failure)
                        pass
        finally:
            try:
                container.remove(force=True)
            except Exception:  # noqa: BLE001
                pass
        return SandboxResult(code, logs[-200_000:], time.monotonic() - start, timed_out, "docker", self.describe())

    # ------------------------------------------------------------------ local (dev only)
    def _run_local(self, workspace, script, collect, out_dir, timeout, env) -> SandboxResult:
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="gf-sbx-") as tmp:
            work = Path(tmp) / "work"
            shutil.copytree(workspace, work, ignore=shutil.ignore_patterns("node_modules"))
            e = {**os.environ, "GAMEFORGE_DEPS": self.s.sandbox_local_deps, "CI": "1", **env}
            e.pop("ANTHROPIC_API_KEY", None)
            e.pop("OPENAI_API_KEY", None)
            timed_out = False
            try:
                p = subprocess.run(["bash", "-lc", script], cwd=work, env=e, capture_output=True, text=True,
                                   timeout=timeout)
                code, out = p.returncode, p.stdout + p.stderr
            except subprocess.TimeoutExpired as exc:
                timed_out, code = True, 124
                out = (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            if out_dir is not None:
                for c in collect:
                    src = work / c
                    if src.is_dir():
                        shutil.copytree(src, out_dir / c, dirs_exist_ok=True)
                    elif src.is_file():
                        (out_dir / c).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, out_dir / c)
        return SandboxResult(code, out[-200_000:], time.monotonic() - start, timed_out, "local", self.describe())
