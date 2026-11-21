from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class GeneratedImage:
    png: bytes
    provider: str
    model: str
    provenance: str  # "ai" | "procedural"
    meta: dict[str, Any] = field(default_factory=dict)
    cost_usd: float = 0.0


class ImageGenerationError(RuntimeError):
    pass


class ImageProvider(ABC):
    name: str
    provenance: str

    @abstractmethod
    def generate(self, prompt: str, width: int, height: int, transparent: bool,
                 hints: dict[str, Any] | None = None) -> GeneratedImage:
        """Generate an image approximately matching width x height."""
