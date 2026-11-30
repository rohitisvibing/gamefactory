"""OpenAI-compatible chat completions provider (OpenAI, vLLM, Ollama, OpenRouter, ...)."""

from __future__ import annotations

from typing import Any

import httpx

from gameforge.tools.llm.base import LLMError, LLMProvider, LLMUsage, estimate_cost


class OpenAICompatProvider(LLMProvider):
    name = "openai_compat"

    def __init__(self, model: str, api_key: str, base_url: str, timeout: float = 600.0) -> None:
        self.model = model
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._timeout = timeout

    def _post(self, body: dict[str, Any]) -> tuple[str, LLMUsage]:
        try:
            r = httpx.post(f"{self._base}/chat/completions", json=body, headers=self._headers, timeout=self._timeout)
        except httpx.HTTPError as exc:
            raise LLMError(f"openai-compatible connection error: {exc}") from exc
        if r.status_code >= 400:
            raise LLMError(f"openai-compatible API error {r.status_code}: {r.text[:500]}")
        data = r.json()
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise LLMError("response truncated (finish_reason=length)")
        text = choice["message"].get("content") or ""
        u = data.get("usage", {})
        tin, tout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
        return text, LLMUsage(self.name, self.model, tin, tout, estimate_cost(self.model, tin, tout), 1)

    def _complete_json(self, system, prompt, schema, max_tokens, effort, images=None):  # type: ignore[override]
        import base64

        from gameforge.tools.llm.base import CACHE_BREAK

        prompt = prompt.replace(CACHE_BREAK, "\n")

        user: Any = prompt
        if images:
            user = [*({"type": "image_url", "image_url": {"url": f"data:{mt};base64,{base64.b64encode(d).decode()}"}}
                      for mt, d in images), {"type": "text", "text": prompt}]
        return self._post({
            "model": self.model,
            "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "output", "strict": True, "schema": schema}},
        })

    def complete_text(self, system, prompt, max_tokens=8000, effort="medium"):  # type: ignore[override]
        return self._post({
            "model": self.model,
            "max_completion_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        })
