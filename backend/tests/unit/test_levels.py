import pytest

from gameforge.agents.design import CURVES, PATTERNS, deterministic_level_design
from gameforge.agents.levels import connected_to_top, generate_level, neighbors, row_len, validate_level
from gameforge.agents.spec import deterministic_spec
from gameforge.schemas.game import LevelOutline


def test_neighbors_symmetric():
    for r in range(10):
        for c in range(row_len(r)):
            for nr, nc in neighbors(r, c, 10):
                assert (r, c) in neighbors(nr, nc, 10)


@pytest.mark.parametrize("pattern", PATTERNS)
@pytest.mark.parametrize("seed", range(5))
def test_generated_levels_are_valid(pattern, seed):
    o = LevelOutline(index=3, name="t", pattern=pattern, rows=9, colors=5, descent_interval=8, stone_ratio=0.12,
                     shot_limit=0, notes="")
    lvl = generate_level(o, seed=seed)
    assert validate_level(lvl) == []
    assert len(connected_to_top(lvl.grid)) == sum(ch != "." for row in lvl.grid for ch in row)


def test_validator_catches_floating_and_bad_rows():
    o = LevelOutline(index=0, name="t", pattern="rows", rows=3, colors=3, descent_interval=8, stone_ratio=0,
                     shot_limit=0, notes="")
    lvl = generate_level(o)
    bad = lvl.model_copy(update={"grid": [*lvl.grid, "." * row_len(3), "....0......"]})
    assert any("floating" in e for e in validate_level(bad))
    bad2 = lvl.model_copy(update={"grid": [lvl.grid[0][:-1], *lvl.grid[1:]]})
    assert any("length" in e for e in validate_level(bad2))
    assert any("shot limit" in e for e in validate_level(lvl.model_copy(update={"shot_limit": 2})))


def test_level_design_progression_matches_spec():
    spec = deterministic_spec({"title": "Reef Pop", "request": "underwater bubble shooter with power-ups and 20 levels",
                               "genre": "auto", "theme": "", "difficulty": "hard", "platform": "web_responsive",
                               "options": {}})
    d = deterministic_level_design(spec, CURVES["hard"])
    assert len(d.outlines) == 20
    assert d.outlines[0].rows <= 4 and d.outlines[0].colors <= 3
    assert d.outlines[-1].rows >= d.outlines[5].rows
