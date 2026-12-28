from __future__ import annotations

from app.agents.base import AdapterConfigError, AgentAdapter
from app.agents.bridge import BridgeAdapter, BridgeCoordinator
from app.agents.gemini import GeminiAdapter
from app.agents.mock import MockAdapter
from app.agents.openai_compat import OpenAICompatAdapter
from app.config import Settings
from app.db import AgentConfigInternal
from app.models import AgentMode, AgentProvider


class AdapterRegistry:
    """Resolves a runtime AgentAdapter from an AgentConfigInternal record."""

    def __init__(
        self,
        settings: Settings,
        bridge_coordinator: BridgeCoordinator,
        mock_chunk_delay_sec: float = 0.01,
    ) -> None:
        self._settings = settings
        self._bridge_coordinator = bridge_coordinator
        self._mock_chunk_delay_sec = mock_chunk_delay_sec

    def resolve(self, cfg: AgentConfigInternal) -> AgentAdapter:
        if cfg.mode == AgentMode.MOCK:
            return MockAdapter(chunk_delay_sec=self._mock_chunk_delay_sec)

        if cfg.mode == AgentMode.BRIDGE:
            return BridgeAdapter(
                coordinator=self._bridge_coordinator,
                timeout_sec=self._settings.default_bridge_timeout_sec,
            )

        # AgentMode.API
        if cfg.provider == AgentProvider.GEMINI:
            return GeminiAdapter(
                api_key=cfg.api_key,
                model_name=cfg.model_name,
                base_url=cfg.base_url or self._settings.gemini_base_url,
            )

        if cfg.provider == AgentProvider.OPENAI_COMPAT:
            return OpenAICompatAdapter(
                api_key=cfg.api_key,
                model_name=cfg.model_name,
                base_url=cfg.base_url,
            )

        raise AdapterConfigError(
            f"Agent '{cfg.agent_id}' is set to 'api' mode but provider '{cfg.provider}' does not support direct API calls."
        )
