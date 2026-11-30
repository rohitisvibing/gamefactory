"""Shared helpers for building a game workspace: generic template + kit + generated source + assets."""

from __future__ import annotations

import io
import json
import re
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from gameforge.config import get_settings

ALLOWED_PATH = re.compile(r"^(src/game/[A-Za-z0-9_\-/]+\.ts|tests/[A-Za-z0-9_\-/]+\.test\.ts)$")
FORBIDDEN = [
    (re.compile(r"\bfetch\s*\("), "network access (fetch)"),
    (re.compile(r"XMLHttpRequest|WebSocket\s*\("), "network access"),
    (re.compile(r"\beval\s*\(|new\s+Function\s*\("), "dynamic code evaluation"),
    (re.compile(r"\blocalStorage\b|\bsessionStorage\b"), "direct storage access (use kit.saveData/loadData)"),
    (re.compile(r"""from\s+["'](?!phaser["']|@kit["'/]|\.{1,2}/|vitest["'])[^"']+["']"""), "unsupported import"),
    (re.compile(r"""\b(load\.(audio|json|atlas|spritesheet|tilemapTiledJSON)|load\.image\s*\(\s*["'][^"']+["']\s*,)"""),
     "loading files other than the generated assets"),
]
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def kit_sources() -> dict[str, str]:
    root = Path(get_settings().kit_dir) / "src"
    return {p.name: p.read_text() for p in sorted(root.glob("*.ts"))}


def kit_contract() -> str:
    return (Path(get_settings().kit_dir) / "CONTRACT.md").read_text()


def example_game() -> dict[str, str]:
    root = Path(get_settings().kit_dir) / "example"
    return {str(p.relative_to(root)): p.read_text() for p in sorted(root.rglob("*.ts"))}


def validate_files(files: dict[str, str]) -> list[str]:
    """Static policy checks on generated source (paths, entry point, forbidden APIs)."""
    problems: list[str] = []
    for path, content in files.items():
        if not ALLOWED_PATH.match(path) or ".." in path:
            problems.append(f"{path}: files must be src/game/**/*.ts or tests/**/*.test.ts")
            continue
        if re.search(r"@ts-(ignore|nocheck|expect-error)", content):
            problems.append(f"{path}: type-check suppression comments are not allowed")
        code = re.sub(r"//[^\n]*|/\*.*?\*/", "", content, flags=re.S)
        for rx, why in FORBIDDEN:
            m = rx.search(code)
            if m:
                problems.append(f"{path}: {why} is not allowed (`{m.group(0)[:60]}`)")
    if "src/game/index.ts" not in files:
        problems.append("missing src/game/index.ts (must `export const game: GameDefinition`)")
    elif not re.search(r"export\s+const\s+game\b", files["src/game/index.ts"]):
        problems.append("src/game/index.ts must `export const game: GameDefinition = {...}`")
    if len(files) > 40:
        problems.append(f"too many files ({len(files)}); keep it under 40")
    return problems


def merge_files(base: dict[str, str], update: list[dict]) -> dict[str, str]:
    out = dict(base)
    for f in update:
        path = f["path"].lstrip("./")
        if f["content"] == "":
            out.pop(path, None)
        else:
            out[path] = f["content"]
    return out


def apply_changes(base: dict[str, str], edits: list[dict], files: list[dict]) -> tuple[dict[str, str], list[str]]:
    """Apply find/replace edits then whole-file writes. Returns (new files, problems with edits that didn't apply)."""
    out = dict(base)
    problems: list[str] = []
    for e in edits:
        path = e["path"].lstrip("./")
        if path not in out:
            problems.append(f"edit to {path}: file does not exist")
            continue
        n = out[path].count(e["find"]) if e["find"] else 0
        if n != 1:
            problems.append(f"edit to {path}: `find` snippet matched {n} times (must match exactly once): "
                            f"{e['find'][:120]!r}")
            continue
        out[path] = out[path].replace(e["find"], e["replace"], 1)
    return merge_files(out, files), problems


def topo_order(items: list[dict]) -> list[dict]:
    """Order planned files so each comes after the files it depends on (cycles keep plan order)."""
    by_path = {i["path"]: i for i in items}
    done: list[str] = []
    visiting: set[str] = set()

    def visit(p: str) -> None:
        if p in done or p in visiting or p not in by_path:
            return
        visiting.add(p)
        for d in by_path[p].get("depends_on", []):
            visit(d)
        visiting.discard(p)
        done.append(p)

    for i in items:
        visit(i["path"])
    return [by_path[p] for p in done]


def placeholder_png(width: int, height: int, transparent: bool, seed: int) -> bytes:
    hue = (seed * 67) % 360
    import colorsys

    r, g, b = (int(c * 255) for c in colorsys.hsv_to_rgb(hue / 360, 0.55, 0.9))
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0) if transparent else (r // 3, g // 3, b // 3, 255))
    if transparent:
        ImageDraw.Draw(img).rounded_rectangle([1, 1, width - 2, height - 2], radius=min(width, height) // 5,
                                              fill=(r, g, b, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def build_workspace(dest: Path, *, title: str, files: dict[str, str], assets: list[dict],
                    asset_bytes: dict[str, bytes] | None = None, include_qa: bool = False) -> None:
    """Template + kit + generated source + assets (real bytes, or placeholders when asset_bytes is None)."""
    s = get_settings()
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(Path(s.templates_dir) / "game", dest, ignore=shutil.ignore_patterns("node_modules", "dist"))
    shutil.copytree(Path(s.kit_dir) / "src", dest / "src" / "kit")
    for path, content in files.items():
        p = dest / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    adir = dest / "public" / "assets"
    adir.mkdir(parents=True, exist_ok=True)
    items = []
    for i, a in enumerate(assets):
        data = (asset_bytes or {}).get(a["file"])
        if data is None:
            data = placeholder_png(int(a["width"]), int(a["height"]), a.get("kind") != "background"
                                   and a.get("transparent", True), i)
            fname = f"{a['key']}.png"
        else:
            fname = a["file"]
        (adir / fname).write_bytes(data)
        items.append({"key": a["key"], "file": fname, "kind": a["kind"], "width": int(a["width"]),
                      "height": int(a["height"]), "description": a.get("description", "")})
    (dest / "src" / "generated" / "assets.json").write_text(json.dumps({"basePath": "assets/", "items": items},
                                                                       indent=2))
    html = (dest / "index.html").read_text().replace("%GAME_TITLE%", title.replace("<", ""))
    (dest / "index.html").write_text(html)
    if include_qa:
        (dest / ".qa").mkdir(exist_ok=True)
        shutil.copy(Path(s.qa_dir) / "playtest.mjs", dest / ".qa" / "playtest.mjs")


# vite build, rerun when the kernel kills it (137 = SIGKILL, normally out of memory): that is not a code defect.
VITE_BUILD = ("for i in 1 2 3; do NODE_OPTIONS=--max-old-space-size=1024 node_modules/.bin/vite build > .gf/build.log 2>&1; "
              "c=$?; echo $c > .gf/build.code; [ $c -lt 128 ] && break; sleep 10; done")


class SandboxKilled(RuntimeError):
    """The sandbox killed a process. Retry the task; never report it to the LLM as a bug."""


def check_killed(code: str, what: str) -> None:
    if code.strip().isdigit() and int(code) >= 128:
        raise SandboxKilled(f"{what} was killed (exit {code.strip()}); Docker is probably low on memory")


def read_text(p: Path, default: str = "") -> str:
    return ANSI.sub("", p.read_text(errors="replace")) if p.exists() else default


def ts_errors(log: str, limit: int = 60) -> list[str]:
    return [ln.strip() for ln in ANSI.sub("", log).splitlines() if "error TS" in ln][:limit]
