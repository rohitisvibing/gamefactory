from gameforge.agents.architect import standard_tasks
from gameforge.agents.design import design_problems
from gameforge.agents.spec import derive_acceptance
from gameforge.agents.workspace import apply_changes, merge_files, topo_order, validate_files
from gameforge.orchestrator.pipeline import STANDARD_PRODUCTION, validate_plan
from gameforge.schemas.game import GameDesign, GameSpec
from gameforge.tools.llm.base import to_strict_json_schema


def make_spec(**kw) -> GameSpec:
    base = dict(title="Lantern Knight", genre="side-scrolling platformer", genre_tags=["platformer"],
                pitch="A knight with a lantern.", theme="haunted castle", tone="spooky", perspective="side view",
                core_loop="run, jump, light braziers", player_objective="reach the exit", mechanics=["double jump"],
                controls=["arrows", "space to jump"], win_condition="reach the exit", lose_condition="lose all hearts",
                scoring="coins", level_count=3, difficulty="normal", difficulty_progression="more ghosts",
                platform="web_responsive", visual_style="pixel art", audio_direction="chiptune",
                must_have=["double jump", "ghost enemies"], assumptions=[])
    return GameSpec(**{**base, **kw})


def make_design(**kw) -> GameDesign:
    base = dict(design_markdown="# design", width=1280, height=720, physics="arcade", gravity_y=900,
                controls={"keys": ["ArrowLeft", "ArrowRight", "Space"], "pointer": "tap", "instructions": ["jump"]},
                entities=[{"name": "Knight", "role": "player", "behaviour": "runs", "asset_key": "knight"},
                          {"name": "Ghost", "role": "enemy", "behaviour": "floats", "asset_key": "ghost"}],
                rules=["r"], win_condition="w", lose_condition="l", scoring=["s"], lives=3,
                levels=[{"index": i, "name": f"L{i}", "description": "d", "parameters": "p"} for i in range(3)],
                screens=["menu"], feel=["shake"], implementation_notes="n",
                assets=[{"key": "knight", "kind": "sprite", "width": 96, "height": 128, "transparent": True,
                         "shape": "tall", "description": "knight"},
                        {"key": "ghost", "kind": "sprite", "width": 96, "height": 96, "transparent": True,
                         "shape": "any", "description": "ghost"},
                        {"key": "castle_bg", "kind": "background", "width": 1280, "height": 720,
                         "transparent": False, "shape": "wide", "description": "castle"}])
    return GameDesign(**{**base, **kw})


def test_acceptance_includes_every_must_have():
    crit = derive_acceptance(make_spec()).criteria
    texts = [c.description for c in crit]
    assert "Requirement: double jump" in texts and "Requirement: ghost enemies" in texts
    assert {"controls_respond", "design_conformance", "victory", "game_over"} <= {c.check for c in crit}


def test_standard_plan_is_valid_and_has_no_fixed_engine_agents():
    tasks = standard_tasks()
    assert validate_plan([t.model_dump() for t in tasks]) == []
    agents = {t.agent for t in tasks}
    assert "gameplay" in agents and not agents & {"mechanics", "levels", "level_designer"}


def test_design_problems_detects_bad_designs():
    spec = make_spec()
    assert design_problems(spec, make_design()) == []
    bad = make_design(levels=[{"index": 0, "name": "a", "description": "d", "parameters": "p"}],
                      entities=[{"name": "X", "role": "player", "behaviour": "b", "asset_key": "missing_key"}],
                      controls={"keys": [], "pointer": "none", "instructions": []})
    probs = " | ".join(design_problems(spec, bad))
    assert "exactly 3" in probs and "unknown asset keys" in probs and "at least one control" in probs


def test_validate_files_enforces_policy():
    ok = {"src/game/index.ts": "import * as kit from \"@kit\";\nexport const game = {};",
          "src/game/scenes/Play.ts": "import Phaser from \"phaser\";\nimport { X } from \"../config\";",
          "tests/rules.test.ts": "import { it } from \"vitest\";"}
    assert validate_files(ok) == []
    bad = {"src/game/index.ts": "export const game = {}; fetch('/x'); localStorage.x = 1;",
           "src/kit/hack.ts": "x", "src/game/a.ts": "import fs from \"fs\"; // @ts-ignore"}
    probs = " | ".join(validate_files(bad))
    assert "fetch" in probs and "storage" in probs and "suppression" in probs and "src/kit/hack.ts" in probs and "unsupported import" in probs
    assert "missing src/game/index.ts" in " ".join(validate_files({"src/game/a.ts": "x"}))


def test_merge_files_updates_and_deletes():
    base = {"src/game/a.ts": "1", "src/game/b.ts": "2"}
    out = merge_files(base, [{"path": "src/game/a.ts", "content": "11"}, {"path": "src/game/b.ts", "content": ""},
                             {"path": "./src/game/c.ts", "content": "3"}])
    assert out == {"src/game/a.ts": "11", "src/game/c.ts": "3"}


def test_apply_changes_edits_and_reports_bad_edits():
    base = {"src/game/a.ts": "const x = 1;\nconst y = 1;\n", "src/game/b.ts": "b"}
    out, probs = apply_changes(base, [{"path": "src/game/a.ts", "find": "const x = 1;", "replace": "const x = 2;"},
                                      {"path": "src/game/a.ts", "find": "const", "replace": "let"},
                                      {"path": "src/game/zz.ts", "find": "q", "replace": "r"}],
                               [{"path": "src/game/c.ts", "content": "c"}])
    assert out["src/game/a.ts"].startswith("const x = 2;") and out["src/game/c.ts"] == "c"
    assert len(probs) == 2 and "matched 2 times" in probs[0] and "does not exist" in probs[1]


def test_topo_order_puts_dependencies_first():
    items = [{"path": "src/game/index.ts", "depends_on": ["src/game/scenes/Play.ts", "src/game/config.ts"]},
             {"path": "src/game/scenes/Play.ts", "depends_on": ["src/game/config.ts"]},
             {"path": "src/game/config.ts", "depends_on": []}]
    assert [i["path"] for i in topo_order(items)] == ["src/game/config.ts", "src/game/scenes/Play.ts",
                                                      "src/game/index.ts"]


def test_validate_plan_detects_cycles_and_unknown_agents():
    tasks = [{"key": t.key, "agent": t.agent, "depends_on": list(t.depends_on)} for t in STANDARD_PRODUCTION]
    tasks[0]["depends_on"] = ["release"]
    assert any("cycle" in e for e in validate_plan(tasks))
    assert any("not allowed" in e for e in validate_plan([{"key": "x", "agent": "hacker", "depends_on": []}]))


def test_strict_schema_is_self_contained():
    schema = to_strict_json_schema(GameSpec)
    text = str(schema)
    assert "$ref" not in text and "$defs" not in text
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])


def test_strict_schema_keeps_fields_named_like_keywords():
    # Regression: a field literally called "title" was stripped along with schema "title" metadata.
    import inspect

    import gameforge.schemas as schemas_pkg
    from pydantic import BaseModel

    schema = to_strict_json_schema(GameSpec)
    assert "title" in schema["properties"] and "title" in schema["required"]

    mods = [m for _, m in inspect.getmembers(schemas_pkg, inspect.ismodule)] + [schemas_pkg]
    models = {c for m in mods for _, c in inspect.getmembers(m, inspect.isclass)
              if issubclass(c, BaseModel) and c is not BaseModel and c.__module__.startswith("gameforge.schemas")}
    for model in models:
        s = to_strict_json_schema(model)
        assert set(s.get("properties", {})) == set(model.model_json_schema().get("properties", {})), model.__name__
