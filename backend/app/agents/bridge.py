from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from app.agents.base import (
    AgentAdapter,
    AgentRequest,
    AgentResponse,
    StreamCallback,
    estimate_tokens,
)
from app.models import BridgePendingState


@dataclass
class _PendingBridgeTurn:
    state: BridgePendingState
    event: asyncio.Event = field(default_factory=asyncio.Event)
    reply_content: str | None = None
    skipped: bool = False
    skip_reason: str | None = None


from collections.abc import Awaitable, Callable

OnBridgeWaiting = Callable[[BridgePendingState], Awaitable[None]]


class BridgeCoordinator:
    """Coordinates external agent turns (Pickle MCP / web bridge / manual relay)."""

    def __init__(self) -> None:
        self._pending: dict[str, _PendingBridgeTurn] = {}
        self._on_waiting: OnBridgeWaiting | None = None

    def set_on_waiting(self, callback: OnBridgeWaiting | None) -> None:
        self._on_waiting = callback

    def get_pending(self, room_id: str) -> BridgePendingState | None:
        turn = self._pending.get(room_id)
        return turn.state if turn is not None else None

    def list_all_pending(self) -> list[BridgePendingState]:
        return [turn.state for turn in self._pending.values()]

    async def register_turn(self, state: BridgePendingState) -> _PendingBridgeTurn:
        turn = _PendingBridgeTurn(state=state)
        self._pending[state.room_id] = turn
        if self._on_waiting is not None:
            await self._on_waiting(state)
        return turn

    def clear_turn(self, room_id: str) -> None:
        self._pending.pop(room_id, None)

    def submit_reply(self, room_id: str, agent_id: str, content: str) -> bool:
        turn = self._pending.get(room_id)
        if turn is None or turn.state.agent_id != agent_id:
            return False
        turn.reply_content = content.strip()
        turn.event.set()
        return True

    def skip_turn(
        self, room_id: str, agent_id: str | None = None, reason: str = "사용자가 건너뜀"
    ) -> bool:
        turn = self._pending.get(room_id)
        if turn is None:
            return False
        if agent_id is not None and turn.state.agent_id != agent_id:
            return False
        turn.skipped = True
        turn.skip_reason = reason
        turn.event.set()
        return True


class BridgeAdapter(AgentAdapter):
    """Waits for an external agent reply (MCP, dedicated web endpoint, or manual relay)."""

    def __init__(
        self,
        *,
        coordinator: BridgeCoordinator,
        timeout_sec: int = 120,
    ) -> None:
        self._coordinator = coordinator
        self._timeout_sec = timeout_sec

    async def generate(
        self,
        request: AgentRequest,
        on_chunk: StreamCallback | None = None,
    ) -> AgentResponse:
        full_prompt = (
            f"[역할 안내]\n{request.system_prompt}\n\n"
            f"[현재 라운드 요청]\n{request.user_prompt}"
        )
        pending_state = BridgePendingState(
            room_id=request.room_id,
            agent_id=request.agent_id,
            round_no=request.round_no,
            phase=request.phase,
            prompt_text=full_prompt,
            timeout_sec=self._timeout_sec,
        )
        turn = await self._coordinator.register_turn(pending_state)
        try:
            try:
                await asyncio.wait_for(turn.event.wait(), timeout=self._timeout_sec)
            except asyncio.TimeoutError:
                return AgentResponse(
                    content="",
                    model_name=f"bridge-{request.agent_id}",
                    skipped=True,
                    skip_reason=f"응답 대기 시간({self._timeout_sec}초) 초과로 자동 건너뜀",
                )

            if turn.skipped or not turn.reply_content:
                return AgentResponse(
                    content="",
                    model_name=f"bridge-{request.agent_id}",
                    skipped=True,
                    skip_reason=turn.skip_reason or "응답 없이 건너뜀",
                )

            content = turn.reply_content
            if on_chunk is not None:
                await on_chunk(content)

            return AgentResponse(
                content=content,
                model_name=f"bridge-{request.agent_id}",
                input_tokens=estimate_tokens(full_prompt),
                output_tokens=estimate_tokens(content),
            )
        finally:
            self._coordinator.clear_turn(request.room_id)
