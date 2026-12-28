from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from app.models import DebatePhase

StreamCallback = Callable[[str], Awaitable[None]]


class AdapterError(Exception):
    """Base error raised when an agent adapter cannot complete a turn."""


class AdapterConfigError(AdapterError):
    """Raised when an adapter is misconfigured (e.g., missing API key)."""


@dataclass(slots=True)
class AgentRequest:
    room_id: str
    agent_id: str
    display_name: str
    round_no: int
    phase: DebatePhase
    system_prompt: str
    user_prompt: str
    max_tokens: int
    images: list[dict[str, str]] = field(default_factory=list)


@dataclass(slots=True)
class AgentResponse:
    content: str
    model_name: str
    input_tokens: int = 0
    output_tokens: int = 0
    skipped: bool = False
    skip_reason: str | None = None


def estimate_tokens(text: str) -> int:
    """Fast, dependency-free token approximation suitable for Korean + English."""
    if not text:
        return 0
    # Korean UTF-8 characters average ~1.5-2 chars/token; conservative estimate.
    return max(1, int(len(text) / 2.2))


class AgentAdapter(ABC):
    """Unified interface for API, Bridge, and Mock agents."""

    @abstractmethod
    async def generate(
        self,
        request: AgentRequest,
        on_chunk: StreamCallback | None = None,
    ) -> AgentResponse:
        """Generate a single turn response, optionally streaming delta chunks."""
