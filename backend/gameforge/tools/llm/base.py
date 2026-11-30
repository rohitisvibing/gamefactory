"""LLM provider abstraction."""

from __future__ import annotations

import copy
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

# USD per 1M tokens (input, output). Override via settings key "pricing".
DEFAULT_PRICING: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


@dataclass
class LLMUsage:
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0
    notes: list[str] = field(default_factory=list)

    def add(self, other: LLMUsage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cost_usd += other.cost_usd
        self.calls += other.calls


class LLMError(RuntimeError):
    pass


class LLMRefusal(LLMError):
    pass


def estimate_cost(model: str, tin: int, tout: int, cache_write: int = 0, cache_read: int = 0) -> float:
    """`tin` excludes cached tokens. Cache writes cost 1.25x and cache reads 0.1x the input price."""
    pin, pout = DEFAULT_PRICING.get(model, (0.0, 0.0))
    return (tin * pin + cache_write * pin * 1.25 + cache_read * pin * 0.1 + tout * pout) / 1_000_000


_STRIP = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength",
          "minItems", "maxItems", "default", "title", "pattern"}


def to_strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic schema -> self-contained schema accepted by structured-output APIs.

    Inlines $refs, removes numeric/length constraints (re-validated by Pydantic afterwards),
    forbids additional properties and marks every property required.
    """
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return walk(copy.deepcopy(defs[name]))
            out = {}
            for k, v in node.items():
                if k == "properties" and isinstance(v, dict):
                    # Keys here are field names (e.g. a field called "title"), not schema keywords.
                    out[k] = {name: walk(sub) for name, sub in v.items()}
                elif k not in _STRIP:
                    out[k] = walk(v)
            if out.get("type") == "object" and "properties" in out:
                out["additionalProperties"] = False
                out["required"] = list(out["properties"].keys())
            return out
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(raw)


# An image attached to a prompt: (media_type, bytes), e.g. ("image/png", b"...").
ImageInput = tuple[str, bytes]

# Put this marker in a prompt to make everything before it a cacheable prefix (Anthropic prompt caching).
# Providers without caching simply drop the marker.
CACHE_BREAK = "\n<<<GF_CACHE_BREAK>>>\n"


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def _complete_json(self, system: str, prompt: str, schema: dict[str, Any], max_tokens: int,
                       effort: str, images: list[ImageInput] | None = None) -> tuple[str, LLMUsage]:
        """Return raw JSON text constrained to `schema` plus usage. `images` are attached to the user turn."""

    @abstractmethod
    def complete_text(self, system: str, prompt: str, max_tokens: int = 8000, effort: str = "medium") -> tuple[str, LLMUsage]:
        ...

    def structured(self, system: str, prompt: str, output: type[T], *, max_tokens: int = 16000,
                   effort: str = "medium", repair_attempts: int = 2,
                   images: list[ImageInput] | None = None) -> tuple[T, LLMUsage]:
        schema = to_strict_json_schema(output)
        total = LLMUsage(provider=self.name, model=self.model)
        current_prompt = prompt
        last_err: Exception | None = None
        for attempt in range(repair_attempts + 1):
            raw, usage = self._complete_json(system, current_prompt, schema, max_tokens, effort, images)
            total.add(usage)
            try:
                return output.model_validate(json.loads(raw)), total
            except (ValidationError, json.JSONDecodeError) as exc:  # repair loop
                last_err = exc
                total.notes.append(f"validation failed on attempt {attempt + 1}")
                current_prompt = (
                    f"{prompt}\n\nYour previous answer failed validation:\n{str(exc)[:3000]}\n"
                    f"Previous answer:\n{raw[:6000]}\nReturn a corrected JSON object."
                )
        raise LLMError(f"structured output failed validation after {repair_attempts + 1} attempts: {last_err}")
