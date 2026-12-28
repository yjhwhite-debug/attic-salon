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


class OpenAICompatAdapter(AgentAdapter):
    """Lightweight async OpenAI-compatible SSE adapter.

    Works with Meta Model API (https://api.meta.ai/v1), OpenRouter
    (https://openrouter.ai/api/v1), or any OpenAI-compatible endpoint.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        base_url: str,
        timeout_sec: float = 90.0,
    ) -> None:
        if not api_key.strip():
            raise AdapterConfigError("API key is not configured for OpenAI-compatible agent.")
        if not base_url.strip():
            raise AdapterConfigError("Base URL is not configured for OpenAI-compatible agent.")
        if not model_name.strip():
            raise AdapterConfigError("Model name is not configured for OpenAI-compatible agent.")

        self._api_key = api_key.strip()
        self._model_name = model_name.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout_sec = timeout_sec

    async def generate(
        self,
        request: AgentRequest,
        on_chunk: StreamCallback | None = None,
    ) -> AgentResponse:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        user_content: Any
        if request.images:
            blocks: list[dict[str, Any]] = [
                {"type": "text", "text": request.user_prompt}
            ]
            for img in request.images:
                blocks.append(
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{img['mime_type']};base64,{img['b64_data']}"
                        },
                    }
                )
            user_content = blocks
        else:
            user_content = request.user_prompt

        payload: dict[str, Any] = {
            "model": self._model_name,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": user_content},
            ],
            "max_tokens": request.max_tokens,
            "temperature": 0.7,
            "stream": True,
        }

        collected: list[str] = []
        input_tokens = 0
        output_tokens = 0

        try:
            async with httpx.AsyncClient(timeout=self._timeout_sec) as client:
                async with client.stream(
                    "POST", url, headers=headers, json=payload
                ) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", errors="replace")
                        raise AdapterError(
                            f"OpenAI-compatible API error ({resp.status_code}): {body[:300]}"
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

                        choices = data.get("choices") or []
                        if choices:
                            delta = choices[0].get("delta", {}).get("content")
                            if delta:
                                collected.append(delta)
                                if on_chunk is not None:
                                    await on_chunk(delta)

                        usage = data.get("usage")
                        if isinstance(usage, dict):
                            input_tokens = int(
                                usage.get("prompt_tokens", input_tokens) or 0
                            )
                            output_tokens = int(
                                usage.get("completion_tokens", output_tokens) or 0
                            )
        except httpx.HTTPError as exc:
            raise AdapterError(f"OpenAI-compatible API request failed: {exc}") from exc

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
