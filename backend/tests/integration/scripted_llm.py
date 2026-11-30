"""A scripted stand-in for the LLM used by the integration test (no API key, no cost).

It answers each structured-output request with fixed content for the kit's example game ("Star Catcher"), so the
real pipeline - sandbox self-test, assembly, browser playtest, fix loop, release - runs end to end. It is test-only
and never used by the application.
"""

from __future__ import annotations

from typing import Any

from gameforge.agents.workspace import example_game
from gameforge.tools.llm.base import LLMProvider, LLMUsage

SPEC = {
    "title": "Star Catcher", "genre": "arcade catcher", "genre_tags": ["arcade"], "pitch": "Catch stars, dodge rocks.",
    "theme": "night sky", "tone": "cheerful", "perspective": "front view", "core_loop": "move, catch, dodge",
    "player_objective": "catch enough stars", "mechanics": ["move left/right", "catch stars", "dodge rocks"],
    "controls": ["arrows", "drag"], "win_condition": "catch the target", "lose_condition": "lose 3 lives",
    "scoring": "10 per star", "level_count": 3, "difficulty": "easy", "difficulty_progression": "faster, more rocks",
    "platform": "web_responsive", "visual_style": "cartoon", "audio_direction": "chimes",
    "must_have": ["falling stars", "rocks to dodge"], "assumptions": ["scripted test game"],
}
ASSETS = [
    {"key": "background", "kind": "background", "width": 720, "height": 1080, "transparent": False, "shape": "tall",
     "description": "night sky"},
    {"key": "player", "kind": "sprite", "width": 128, "height": 128, "transparent": True, "shape": "any",
     "description": "basket"},
    {"key": "star", "kind": "icon", "width": 96, "height": 96, "transparent": True, "shape": "any",
     "description": "star"},
    {"key": "rock", "kind": "sprite", "width": 96, "height": 96, "transparent": True, "shape": "circle",
     "description": "rock"},
]
DESIGN = {
    "design_markdown": "# Star Catcher", "width": 720, "height": 1080, "physics": "arcade", "gravity_y": 0,
    "controls": {"keys": ["ArrowLeft", "ArrowRight", "KeyA", "KeyD"], "pointer": "drag", "instructions": ["move"]},
    "entities": [{"name": "Player", "role": "player", "behaviour": "moves", "asset_key": "player"},
                 {"name": "Star", "role": "pickup", "behaviour": "falls", "asset_key": "star"},
                 {"name": "Rock", "role": "obstacle", "behaviour": "falls", "asset_key": "rock"}],
    "rules": ["catch stars"], "win_condition": "target", "lose_condition": "no lives", "scoring": ["10/star"],
    "lives": 3, "levels": [{"index": i, "name": f"L{i + 1}", "description": "d", "parameters": "p"} for i in range(3)],
    "screens": ["menu", "hud", "pause", "end"], "feel": ["shake"], "assets": ASSETS, "implementation_notes": "-",
}


class ScriptedLLM(LLMProvider):
    name = "scripted"
    model = "scripted-test"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def _complete_json(self, system, prompt, schema, max_tokens, effort, images=None):  # type: ignore[override]
        raise NotImplementedError

    def complete_text(self, system, prompt, max_tokens=8000, effort="medium"):  # type: ignore[override]
        return "ok", LLMUsage(provider=self.name, model=self.model, calls=1)

    def structured(self, system, prompt, output, *, max_tokens=16000, effort="medium", repair_attempts=2,
                   images=None):  # type: ignore[override]
        self.calls.append(output.__name__)
        data: dict[str, Any]
        name = output.__name__
        if name == "GameSpec":
            data = SPEC
        elif name == "ArchitectOutput":
            data = {"architecture_markdown": "# Architecture", "risks": [],
                    "modules": [{"name": "src/game/scenes.ts", "responsibility": "scenes", "depends_on": []}]}
        elif name == "GameDesign":
            data = DESIGN
        elif name == "ArtDirection":
            data = {"style": "cartoon", "mood": "calm", "environment": "night sky",
                    "palette": {"background": "#0b1030", "primary": "#ffcc00", "secondary": "#3a7bd5",
                                "accent": "#ff6b6b", "ui_panel": "#222244", "ui_text": "#ffffff"},
                    "motifs": ["stars"], "prompts": [{"key": a["key"], "prompt": a["description"]} for a in ASSETS]}
        elif name == "CodePlan":
            data = {"overview": "scripted plan", "files": [
                {"path": p, "purpose": p, "depends_on": [], "exports": "-"} for p in example_game()]}
        elif name == "SourceFile":
            import re

            path = re.search(r"complete contents of `([^`]+)`", prompt).group(1)  # type: ignore[union-attr]
            data = {"path": path, "content": example_game()[path]}
        elif name == "CodeChanges":
            # Any repair/fix rewrites index.ts with the clean example, which removes an injected defect.
            data = {"summary": "scripted fix", "edits": [],
                    "files": [{"path": "src/game/index.ts", "content": example_game()["src/game/index.ts"]}]}
        elif name == "VisionReview":
            data = {"matches_request": True, "observed_genre": "arcade catcher", "summary": "scripted review",
                    "requirement_checks": ["OK: falling stars", "OK: rocks to dodge"], "issues": [],
                    "quality_score": 7}
        else:  # pragma: no cover
            raise AssertionError(f"unexpected structured output {name}")
        return output.model_validate(data), LLMUsage(provider=self.name, model=self.model, calls=1)
