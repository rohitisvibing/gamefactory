"""Anthropic Claude provider (official `anthropic` SDK)."""

from __future__ import annotations

from typing import Any

import base64
import time

import anthropic
import httpx

from gameforge.tools.llm.base import CACHE_BREAK, ImageInput, LLMError, LLMProvider, LLMRefusal, LLMUsage, estimate_cost

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept the server-side `fallbacks="default"` parameter.
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, model: str, api_key: str | None = None, timeout: float = 600.0) -> None:
        self.model = model
        self.lost_attempts = 0  # dropped streams: billed by the API but with no usage report
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=3)

    def _call(self, system: str, prompt: str, max_tokens: int, effort: str,
              fmt: dict[str, Any] | None, images: list[ImageInput] | None = None) -> tuple[str, LLMUsage]:
        output_config: dict[str, Any] = {"effort": effort}
        if fmt is not None:
            output_config["format"] = fmt
        kwargs: dict[str, Any] = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": self._content(prompt, images)}],
            output_config=output_config,
        )
        self.lost_attempts = 0
        try:
            resp = self._stream_with_retries(kwargs)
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
        fresh = u.input_tokens or 0
        cw = getattr(u, "cache_creation_input_tokens", 0) or 0
        cr = getattr(u, "cache_read_input_tokens", 0) or 0
        tout = u.output_tokens or 0
        usage = LLMUsage(provider=self.name, model=resp.model or self.model, input_tokens=fresh + cw + cr,
                         output_tokens=tout, cost_usd=estimate_cost(self.model, fresh, tout, cw, cr), calls=1,
                         notes=[f"cache read {cr} / write {cw} tokens"] if (cr or cw) else [])
        usage.cost_usd += self.lost_attempts * estimate_cost(self.model, len(system + prompt) // 3, max_tokens)
        return text, usage

    def _stream_once(self, kwargs: dict[str, Any]) -> Any:
        # Always stream: long generations (whole game source files) exceed non-streaming time limits.
        if self.model in _FALLBACK_MODELS:
            # Server-side refusal fallback: on a policy decline the API re-runs on a fallback model.
            with self._client.beta.messages.stream(betas=[FALLBACK_BETA], fallbacks="default", **kwargs) as st:
                return st.get_final_message()
        with self._client.messages.stream(**kwargs) as st:
            return st.get_final_message()

    def _stream_with_retries(self, kwargs: dict[str, Any], attempts: int = 4) -> Any:
        """Retry transient failures that surface mid-stream (dropped connections, overloaded/5xx)."""
        for i in range(attempts):
            try:
                return self._stream_once(kwargs)
            except (httpx.TransportError, anthropic.APIConnectionError, anthropic.InternalServerError) as exc:
                self.lost_attempts += 1
                if i == attempts - 1:
                    raise LLMError(f"anthropic stream failed after {attempts} attempts: {exc}") from exc
                time.sleep(min(30, 3 * 2 ** i))
            except anthropic.APIStatusError as exc:
                if exc.status_code not in (429, 500, 502, 503, 504, 529) or i == attempts - 1:
                    raise
                time.sleep(min(60, 5 * 2 ** i))
        raise AssertionError("unreachable")

    @staticmethod
    def _content(prompt: str, images: list[ImageInput] | None) -> Any:
        blocks: list[dict[str, Any]] = []
        if CACHE_BREAK in prompt:
            prefix, prompt = prompt.split(CACHE_BREAK, 1)
            blocks.append({"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}})
        blocks += [
            {"type": "image", "source": {"type": "base64", "media_type": mt, "data": base64.b64encode(data).decode()}}
            for mt, data in images or []
        ]
        if not blocks:
            return prompt
        blocks.append({"type": "text", "text": prompt})
        return blocks

    def _complete_json(self, system, prompt, schema, max_tokens, effort, images=None):  # type: ignore[override]
        return self._call(system, prompt, max_tokens, effort, {"type": "json_schema", "schema": schema}, images)

    def complete_text(self, system, prompt, max_tokens=8000, effort="medium"):  # type: ignore[override]
        return self._call(system, prompt, max_tokens, effort, None)
