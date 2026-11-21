"""Anthropic Claude provider (official `anthropic` SDK)."""

from __future__ import annotations

from typing import Any

import anthropic

from gameforge.tools.llm.base import LLMError, LLMProvider, LLMRefusal, LLMUsage, estimate_cost

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept the server-side `fallbacks="default"` parameter.
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, model: str, api_key: str | None = None, timeout: float = 600.0) -> None:
        self.model = model
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=3)

    def _call(self, system: str, prompt: str, max_tokens: int, effort: str,
              fmt: dict[str, Any] | None) -> tuple[str, LLMUsage]:
        output_config: dict[str, Any] = {"effort": effort}
        if fmt is not None:
            output_config["format"] = fmt
        kwargs: dict[str, Any] = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config=output_config,
        )
        try:
            if self.model in _FALLBACK_MODELS:
                # Server-side refusal fallback: on a policy decline the API re-runs on a fallback model.
                resp = self._client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                resp = self._client.messages.create(**kwargs)
        except anthropic.RateLimitError as exc:
            raise LLMError(f"anthropic rate limited: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError(f"anthropic connection error: {exc}") from exc

        if resp.stop_reason == "refusal":
            raise LLMRefusal("model declined the request")
        if resp.stop_reason == "max_tokens":
            raise LLMError("response truncated at max_tokens")
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        u = resp.usage
        tin = (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
        tout = u.output_tokens or 0
        usage = LLMUsage(provider=self.name, model=resp.model or self.model, input_tokens=tin,
                         output_tokens=tout, cost_usd=estimate_cost(self.model, tin, tout), calls=1)
        return text, usage

    def _complete_json(self, system, prompt, schema, max_tokens, effort):  # type: ignore[override]
        return self._call(system, prompt, max_tokens, effort, {"type": "json_schema", "schema": schema})

    def complete_text(self, system, prompt, max_tokens=8000, effort="medium"):  # type: ignore[override]
        return self._call(system, prompt, max_tokens, effort, None)
