"""Pipeline templates: the canonical production DAG for each game template."""

from __future__ import annotations

from dataclasses import dataclass

AGENT_STAGES = {
    "spec": "intake", "architect": "planning", "designer": "design", "art_director": "design",
    "asset_gen": "assets", "gameplay": "development", "assembly": "assembly", "qa": "qa", "release": "release",
}

AGENT_NAMES = {
    "spec": "Product / Specification", "architect": "Game Architect", "designer": "Game Designer",
    "art_director": "Art Director", "asset_gen": "Asset Generator", "gameplay": "Gameplay Engineer",
    "assembly": "Assembly", "qa": "QA & Playtest", "release": "Release",
}

# Priority: earlier stages first so in-flight projects finish before new ones start hogging workers.
STAGE_PRIORITY = {"intake": 100, "planning": 110, "design": 120, "assets": 130, "development": 130,
                  "assembly": 140, "qa": 150, "release": 160}

TIMEOUTS = {"gameplay": 3000, "asset_gen": 1800, "assembly": 900, "qa": 1500, "release": 600}


@dataclass(frozen=True)
class PlannedTask:
    key: str
    agent: str
    name: str
    depends_on: tuple[str, ...]


INTAKE = [
    PlannedTask("spec", "spec", "Write game specification", ()),
    PlannedTask("architect", "architect", "Design architecture & production plan", ("spec",)),
]

STANDARD_PRODUCTION = [
    PlannedTask("designer", "designer", "Design the game: rules, entities, controls, levels, assets", ()),
    PlannedTask("art_director", "art_director", "Define art direction & asset prompts", ("designer",)),
    PlannedTask("asset_gen", "asset_gen", "Generate & process visual assets", ("art_director",)),
    PlannedTask("gameplay", "gameplay", "Write the game's source code", ("designer",)),
    PlannedTask("assembly", "assembly", "Assemble & build playable game", ("gameplay", "asset_gen")),
    PlannedTask("qa", "qa", "Playtest, visual review & bug reports", ("assembly",)),
    PlannedTask("release", "release", "Package & deploy release", ("qa",)),
]

ALLOWED_AGENTS = set(AGENT_STAGES)


def validate_plan(tasks: list[dict]) -> list[str]:
    """Validate an architect-produced task graph: known agents, known deps, acyclic, terminal release."""
    errors: list[str] = []
    keys = {t["key"] for t in tasks}
    for t in tasks:
        if t["agent"] not in ALLOWED_AGENTS or t["agent"] in ("spec", "architect"):
            errors.append(f"task {t['key']}: agent {t['agent']} not allowed in production plan")
        for d in t["depends_on"]:
            if d not in keys:
                errors.append(f"task {t['key']}: unknown dependency {d}")
    # cycle detection (Kahn)
    indeg = {t["key"]: 0 for t in tasks}
    for t in tasks:
        for d in t["depends_on"]:
            if d in indeg:
                indeg[t["key"]] += 1
    queue = [k for k, v in indeg.items() if v == 0]
    seen = 0
    children: dict[str, list[str]] = {k: [] for k in indeg}
    for t in tasks:
        for d in t["depends_on"]:
            if d in children:
                children[d].append(t["key"])
    while queue:
        k = queue.pop()
        seen += 1
        for c in children[k]:
            indeg[c] -= 1
            if indeg[c] == 0:
                queue.append(c)
    if seen != len(tasks):
        errors.append("plan contains a dependency cycle")
    required = {"assembly", "qa", "release"}
    agents = {t["agent"] for t in tasks}
    if not required <= agents:
        errors.append(f"plan missing required agents: {sorted(required - agents)}")
    return errors
