from __future__ import annotations

from functools import lru_cache

from gameforge.agents.architect import ArchitectAgent
from gameforge.agents.assembly import AssemblyAgent
from gameforge.agents.assets import AssetGenAgent
from gameforge.agents.base import BaseAgent
from gameforge.agents.design import ArtDirectorAgent, DesignerAgent
from gameforge.agents.gameplay import GameplayAgent
from gameforge.agents.qa import QAAgent
from gameforge.agents.release import ReleaseAgent
from gameforge.agents.spec import SpecAgent

AGENT_CLASSES: list[type[BaseAgent]] = [
    SpecAgent, ArchitectAgent, DesignerAgent, ArtDirectorAgent, AssetGenAgent, GameplayAgent, AssemblyAgent,
    QAAgent, ReleaseAgent,
]


@lru_cache
def _agents() -> dict[str, BaseAgent]:
    return {cls.id: cls() for cls in AGENT_CLASSES}


def get_agent(agent_id: str) -> BaseAgent:
    try:
        return _agents()[agent_id]
    except KeyError as exc:
        raise KeyError(f"unknown agent '{agent_id}'") from exc


def all_agents() -> list[BaseAgent]:
    return list(_agents().values())
