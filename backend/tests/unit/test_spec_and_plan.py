from gameforge.agents.architect import deterministic_plan
from gameforge.agents.spec import derive_acceptance, deterministic_spec, detect_genre
from gameforge.orchestrator.pipeline import STANDARD_PRODUCTION, validate_plan
from gameforge.schemas.game import GameSpec
from gameforge.tools.llm.base import to_strict_json_schema


def proj(request, **kw):
    return {"title": "T", "request": request, "genre": "auto", "theme": "", "difficulty": "normal",
            "platform": "web_responsive", "options": {}, **kw}


def test_spec_parses_levels_theme_powerups():
    s = deterministic_spec(proj("Build me a colorful underwater Bubble Shooter game with progressive difficulty, "
                                "animated bubbles, power-ups, and 20 levels."))
    assert s.genre == "bubble_pop"
    assert s.level_count == 20
    assert "coral" in s.theme
    assert set(s.power_ups) == {"bomb", "rainbow", "lightning"}


def test_spec_records_assumptions():
    s = deterministic_spec(proj("a fun game"))
    assert s.level_count == 12
    assert any("level" in a for a in s.assumptions)


def test_genre_detection():
    assert detect_genre("classic breakout with a paddle", "auto") == "brick_breaker"
    assert detect_genre("anything", "match_three") == "match_three"


def test_acceptance_criteria_map_to_qa_checks():
    s = deterministic_spec(proj("bubble shooter 10 levels"))
    checks = {c.check for c in derive_acceptance(s).criteria}
    assert {"typecheck", "level_complete", "game_over", "victory", "no_console_errors"} <= checks


def test_plan_is_valid_dag_and_falls_back_for_unsupported_genre():
    s = deterministic_spec(proj("endless runner with dodging"))
    plan, md = deterministic_plan(s)
    assert plan.template == "bubble_pop"
    assert "no complete generation pipeline" in plan.template_reason
    assert validate_plan([t.model_dump() for t in plan.tasks]) == []
    assert "Architecture" in md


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
