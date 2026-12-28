from __future__ import annotations

import json
from typing import Any

import httpx

from app.agents.base import (
    AdapterConfigError,
    AdapterError,
    AgentAdapter,
    AgentRequest,
    AgentResponse,
    StreamCallback,
    estimate_tokens,
)


class GeminiAdapter(AgentAdapter):
    """Lightweight async Gemini REST SSE adapter (no heavy SDK dependency)."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_sec: float = 90.0,
    ) -> None:
        if not api_key.strip():
            raise AdapterConfigError("Gemini API key is not configured.")
        self._api_key = api_key.strip()
        self._model_name = model_name.strip() or "gemini-2.5-flash"
        self._base_url = base_url.rstrip("/")
        self._timeout_sec = timeout_sec

    async def generate(
        self,
        request: AgentRequest,
        on_chunk: StreamCallback | None = None,
    ) -> AgentResponse:
        url = f"{self._base_url}/models/{self._model_name}:streamGenerateContent"
        params = {"alt": "sse"}
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        user_parts: list[dict[str, Any]] = [{"text": request.user_prompt}]
        for img in request.images:
            user_parts.append(
                {
                    "inline_data": {
                        "mime_type": img["mime_type"],
                        "data": img["b64_data"],
                    }
                }
            )

        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": request.system_prompt}]},
            "contents": [{"role": "user", "parts": user_parts}],
            "generationConfig": {
                "maxOutputTokens": request.max_tokens,
                "temperature": 0.7,
            },
        }

        collected: list[str] = []
        input_tokens = 0
        output_tokens = 0

        try:
            async with httpx.AsyncClient(timeout=self._timeout_sec) as client:
                async with client.stream(
                    "POST", url, params=params, headers=headers, json=payload
                ) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", errors="replace")
                        raise AdapterError(
                            f"Gemini API error ({resp.status_code}): {body[:300]}"
                        )

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        raw = line.removeprefix("data:").strip()
                        if not raw or raw == "[DONE]":
                            continue
                        try:
                            data = json.loads(raw)
                        except json.JSONDecodeError:
                            continue

                        candidates = data.get("candidates") or []
                        if candidates:
                            parts = (
                                candidates[0].get("content", {}).get("parts") or []
                            )
                            for part in parts:
                                delta = part.get("text")
                                if delta:
                                    collected.append(delta)
                                    if on_chunk is not None:
                                        await on_chunk(delta)

                        usage = data.get("usageMetadata")
                        if isinstance(usage, dict):
                            input_tokens = int(
                                usage.get("promptTokenCount", input_tokens) or 0
                            )
                            output_tokens = int(
                                usage.get("candidatesTokenCount", output_tokens) or 0
                            )
        except httpx.HTTPError as exc:
            raise AdapterError(f"Gemini API request failed: {exc}") from exc

        content = "".join(collected).strip()
        if not input_tokens:
            input_tokens = estimate_tokens(request.system_prompt + request.user_prompt)
        if not output_tokens:
            output_tokens = estimate_tokens(content)

        return AgentResponse(
            content=content,
            model_name=self._model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
