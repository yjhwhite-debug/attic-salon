from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from app.agents.base import AdapterError, AgentRequest
from app.agents.bridge import BridgeCoordinator
from app.agents.registry import AdapterRegistry
from app.config import Settings
from app.db import AgentConfigInternal, Database
from app.models import (
    AgentMode,
    BridgePendingState,
    DebateEvent,
    DebatePhase,
    RoomStatus,
)
from app.orchestrator.broadcaster import RoomEventBroadcaster
from app.orchestrator.guardrails import estimate_cost_usd, is_budget_exceeded
from app.orchestrator.prompts import build_turn_prompts


@dataclass
class _RoomControl:
    task: asyncio.Task[None] | None = None
    resume_event: asyncio.Event = field(default_factory=asyncio.Event)
    stop_requested: bool = False
    synthesize_now_requested: bool = False

    def __post_init__(self) -> None:
        self.resume_event.set()


class DebateOrchestrator:
    """Round-based multi-agent debate state machine with user controls and guardrails."""

    def __init__(
        self,
        *,
        db: Database,
        settings: Settings,
        registry: AdapterRegistry,
        bridge: BridgeCoordinator,
        broadcaster: RoomEventBroadcaster,
    ) -> None:
        self._db = db
        self._settings = settings
        self._registry = registry
        self._bridge = bridge
        self._broadcaster = broadcaster
        self._controls: dict[str, _RoomControl] = {}
        self._bridge.set_on_waiting(self._handle_bridge_waiting)

    async def shutdown(self) -> None:
        for room_id, ctrl in list(self._controls.items()):
            ctrl.stop_requested = True
            ctrl.resume_event.set()
            self._bridge.skip_turn(room_id, reason="서버 종료")
            if ctrl.task and not ctrl.task.done():
                ctrl.task.cancel()
        tasks = [
            ctrl.task
            for ctrl in self._controls.values()
            if ctrl.task is not None and not ctrl.task.done()
        ]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._controls.clear()

    def is_running(self, room_id: str) -> bool:
        ctrl = self._controls.get(room_id)
        return ctrl is not None and ctrl.task is not None and not ctrl.task.done()

    async def start_debate(self, room_id: str) -> bool:
        room = await self._db.get_room(room_id)
        if room is None:
            return False
        if self.is_running(room_id):
            return True

        ctrl = _RoomControl()
        self._controls[room_id] = ctrl
        ctrl.task = asyncio.create_task(self._run_debate(room_id, ctrl))
        return True

    async def pause(self, room_id: str) -> bool:
        ctrl = self._controls.get(room_id)
        if ctrl is None or ctrl.task is None or ctrl.task.done():
            return False
        ctrl.resume_event.clear()
        await self._db.update_room_state(room_id, status=RoomStatus.PAUSED)
        await self._emit(room_id, "room_status", {"status": RoomStatus.PAUSED.value})
        return True

    async def resume(self, room_id: str) -> bool:
        ctrl = self._controls.get(room_id)
        if ctrl is None or ctrl.task is None or ctrl.task.done():
            return False
        ctrl.resume_event.set()
        await self._db.update_room_state(room_id, status=RoomStatus.RUNNING)
        await self._emit(room_id, "room_status", {"status": RoomStatus.RUNNING.value})
        return True

    async def interject(
        self, room_id: str, content: str, *, resume_if_paused: bool = True
    ) -> bool:
        room = await self._db.get_room(room_id)
        if room is None:
            return False
        msg = await self._db.add_message(
            room_id=room_id,
            round_no=room.current_round,
            phase=DebatePhase.USER_INTERJECTION,
            sender_type="user",
            content=content.strip(),
        )
        await self._emit(room_id, "message_complete", msg.model_dump())
        if resume_if_paused and self.is_running(room_id):
            ctrl = self._controls[room_id]
            if not ctrl.resume_event.is_set():
                await self.resume(room_id)
        return True

    async def synthesize_now(self, room_id: str) -> bool:
        room = await self._db.get_room(room_id)
        if room is None:
            return False
        ctrl = self._controls.get(room_id)
        if ctrl is not None and ctrl.task is not None and not ctrl.task.done():
            ctrl.synthesize_now_requested = True
            self._bridge.skip_turn(room_id, reason="사용자가 즉시 최종 결론 요청")
            ctrl.resume_event.set()
            return True

        # If not running (e.g., paused/idle after turns), run synthesis directly.
        ctrl = _RoomControl(synthesize_now_requested=True)
        self._controls[room_id] = ctrl
        ctrl.task = asyncio.create_task(self._run_synthesis_only(room_id, ctrl))
        return True

    async def stop(self, room_id: str) -> bool:
        ctrl = self._controls.get(room_id)
        if ctrl is None or ctrl.task is None or ctrl.task.done():
            await self._db.update_room_state(room_id, status=RoomStatus.PAUSED)
            return True
        ctrl.stop_requested = True
        self._bridge.skip_turn(room_id, reason="사용자가 토론 중단")
        ctrl.resume_event.set()
        return True

    async def submit_bridge_reply(
        self, room_id: str, agent_id: str, content: str
    ) -> bool:
        ok = self._bridge.submit_reply(room_id, agent_id, content)
        if ok:
            await self._db.update_room_state(room_id, status=RoomStatus.RUNNING)
            await self._emit(room_id, "room_status", {"status": RoomStatus.RUNNING.value})
        return ok

    async def skip_bridge(self, room_id: str, agent_id: str | None = None) -> bool:
        ok = self._bridge.skip_turn(room_id, agent_id)
        if ok:
            await self._db.update_room_state(room_id, status=RoomStatus.RUNNING)
            await self._emit(room_id, "room_status", {"status": RoomStatus.RUNNING.value})
        return ok

    async def _handle_bridge_waiting(self, state: BridgePendingState) -> None:
        await self._db.update_room_state(
            state.room_id, status=RoomStatus.WAITING_FOR_BRIDGE
        )
        await self._emit(
            state.room_id,
            "room_status",
            {"status": RoomStatus.WAITING_FOR_BRIDGE.value},
        )
        await self._emit(state.room_id, "bridge_waiting", state.model_dump())

    async def _emit(self, room_id: str, event: str, data: dict) -> None:
        await self._broadcaster.publish(
            DebateEvent(event=event, room_id=room_id, data=data)
        )

    async def _wait_if_paused(self, ctrl: _RoomControl) -> bool:
        """Wait while paused. Returns False if stop was requested."""
        await ctrl.resume_event.wait()
        return not ctrl.stop_requested

    async def _run_debate(self, room_id: str, ctrl: _RoomControl) -> None:
        try:
            room = await self._db.get_room(room_id)
            if room is None:
                return

            agents = await self._db.list_agents(enabled_only=True)
            if not agents:
                await self._db.update_room_state(room_id, status=RoomStatus.ERROR)
                await self._emit(
                    room_id, "error", {"message": "활성화된 에이전트가 없습니다."}
                )
                return

            await self._db.update_room_state(room_id, status=RoomStatus.RUNNING)
            await self._emit(room_id, "room_status", {"status": RoomStatus.RUNNING.value})

            start_round = max(1, room.current_round + 1)
            for round_no in range(start_round, room.max_rounds + 1):
                if ctrl.stop_requested or ctrl.synthesize_now_requested:
                    break

                phase = (
                    DebatePhase.PROPOSAL if round_no == 1 else DebatePhase.CRITIQUE
                )
                await self._db.update_room_state(room_id, current_round=round_no)
                await self._emit(
                    room_id,
                    "round_start",
                    {"round_no": round_no, "phase": phase.value},
                )

                for agent in agents:
                    if not await self._wait_if_paused(ctrl):
                        break
                    if ctrl.synthesize_now_requested:
                        break

                    # Enforce token budget guardrail before each turn.
                    latest_room = await self._db.get_room(room_id)
                    assert latest_room is not None
                    if is_budget_exceeded(
                        latest_room.used_tokens, latest_room.token_budget
                    ):
                        await self._record_system_note(
                            room_id,
                            round_no,
                            f"세션 토큰 예산({latest_room.token_budget:,})에 도달하여 자동 일시정지되었습니다.",
                        )
                        ctrl.resume_event.clear()
                        await self._db.update_room_state(
                            room_id, status=RoomStatus.PAUSED
                        )
                        await self._emit(
                            room_id,
                            "budget_exceeded",
                            {
                                "used_tokens": latest_room.used_tokens,
                                "token_budget": latest_room.token_budget,
                            },
                        )
                        if not await self._wait_if_paused(ctrl):
                            break
                        if ctrl.synthesize_now_requested:
                            break

                    await self._execute_agent_turn(
                        room_id=room_id,
                        agent=agent,
                        round_no=round_no,
                        phase=phase,
                    )

                    if ctrl.stop_requested or ctrl.synthesize_now_requested:
                        break
                    if self._settings.default_turn_cooldown_sec > 0:
                        await asyncio.sleep(self._settings.default_turn_cooldown_sec)

            if ctrl.stop_requested:
                await self._db.update_room_state(room_id, status=RoomStatus.PAUSED)
                await self._emit(
                    room_id, "room_status", {"status": RoomStatus.PAUSED.value}
                )
                return

            await self._run_synthesis_step(room_id, agents)
        except asyncio.CancelledError:
            await self._db.update_room_state(room_id, status=RoomStatus.PAUSED)
            raise
        except Exception as exc:
            await self._db.update_room_state(room_id, status=RoomStatus.ERROR)
            await self._emit(room_id, "error", {"message": str(exc)})
        finally:
            if self._controls.get(room_id) is ctrl:
                self._controls.pop(room_id, None)

    async def _run_synthesis_only(self, room_id: str, ctrl: _RoomControl) -> None:
        try:
            agents = await self._db.list_agents(enabled_only=True)
            if not agents:
                await self._db.update_room_state(room_id, status=RoomStatus.ERROR)
                return
            await self._run_synthesis_step(room_id, agents)
        except Exception as exc:
            await self._db.update_room_state(room_id, status=RoomStatus.ERROR)
            await self._emit(room_id, "error", {"message": str(exc)})
        finally:
            if self._controls.get(room_id) is ctrl:
                self._controls.pop(room_id, None)

    async def _run_synthesis_step(
        self, room_id: str, agents: list[AgentConfigInternal]
    ) -> None:
        room = await self._db.get_room(room_id)
        if room is None:
            return

        synthesizer = _pick_synthesizer(room.synthesizer_agent, agents)
        await self._db.update_room_state(room_id, status=RoomStatus.SYNTHESIZING)
        await self._emit(
            room_id,
            "room_status",
            {
                "status": RoomStatus.SYNTHESIZING.value,
                "synthesizer_agent": synthesizer.agent_id,
            },
        )

        final_content = await self._execute_agent_turn(
            room_id=room_id,
            agent=synthesizer,
            round_no=room.current_round,
            phase=DebatePhase.SYNTHESIS,
        )

        if final_content:
            await self._db.update_room_state(
                room_id, status=RoomStatus.DONE, final_result_md=final_content
            )
            await self._emit(
                room_id,
                "final_result",
                {
                    "synthesizer_agent": synthesizer.agent_id,
                    "final_result_md": final_content,
                },
            )
            await self._emit(room_id, "room_status", {"status": RoomStatus.DONE.value})
        else:
            await self._db.update_room_state(room_id, status=RoomStatus.PAUSED)
            await self._emit(room_id, "room_status", {"status": RoomStatus.PAUSED.value})

    async def _execute_agent_turn(
        self,
        *,
        room_id: str,
        agent: AgentConfigInternal,
        round_no: int,
        phase: DebatePhase,
    ) -> str:
        from app.services.attachments import load_multimodal_images
        from app.services.workspace import (
            WorkspaceSecurityError,
            extract_workspace_blocks,
            write_workspace_file,
        )

        room = await self._db.get_room(room_id)
        assert room is not None
        history = await self._db.list_messages(room_id)
        attachments = await self._db.list_attachments(room_id)
        workspace_files = await self._db.list_workspace_latest(room_id)
        images = (
            await load_multimodal_images(self._db, room_id)
            if agent.mode == AgentMode.API
            else []
        )

        system_prompt, user_prompt = build_turn_prompts(
            agent=agent,
            room=room,
            history=history,
            round_no=round_no,
            phase=phase,
            attachments=attachments,
            workspace_files=workspace_files,
        )
        request = AgentRequest(
            room_id=room_id,
            agent_id=agent.agent_id,
            display_name=agent.display_name,
            round_no=round_no,
            phase=phase,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=self._settings.default_max_tokens_per_turn,
            images=images,
        )

        await self._emit(
            room_id,
            "turn_start",
            {
                "agent_id": agent.agent_id,
                "display_name": agent.display_name,
                "round_no": round_no,
                "phase": phase.value,
                "mode": agent.mode.value,
            },
        )

        async def _on_chunk(delta: str) -> None:
            await self._emit(
                room_id,
                "message_chunk",
                {
                    "agent_id": agent.agent_id,
                    "round_no": round_no,
                    "phase": phase.value,
                    "delta": delta,
                },
            )

        try:
            adapter = self._registry.resolve(agent)
            response = await adapter.generate(request, on_chunk=_on_chunk)
        except AdapterError as exc:
            await self._record_system_note(
                room_id,
                round_no,
                f"[{agent.display_name}] 호출 실패로 이번 턴을 건너뛰었습니다: {exc}",
            )
            return ""
        finally:
            if agent.mode == AgentMode.BRIDGE:
                latest = await self._db.get_room(room_id)
                if latest and latest.status == RoomStatus.WAITING_FOR_BRIDGE:
                    await self._db.update_room_state(room_id, status=RoomStatus.RUNNING)
                    await self._emit(
                        room_id, "room_status", {"status": RoomStatus.RUNNING.value}
                    )

        if response.skipped:
            await self._record_system_note(
                room_id,
                round_no,
                f"[{agent.display_name}] {response.skip_reason or '턴 건너뜀'}",
            )
            return ""

        total_tokens = response.input_tokens + response.output_tokens
        cost = estimate_cost_usd(
            response.model_name, response.input_tokens, response.output_tokens
        )
        msg = await self._db.add_message(
            room_id=room_id,
            round_no=round_no,
            phase=phase,
            sender_type="agent",
            agent_id=agent.agent_id,
            content=response.content,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
        )
        await self._db.update_room_state(room_id, used_tokens_delta=total_tokens)
        await self._db.log_usage(
            room_id=room_id,
            agent_id=agent.agent_id,
            model_name=response.model_name,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            estimated_cost_usd=cost,
        )
        await self._emit(room_id, "message_complete", msg.model_dump())

        # Persist any ```workspace:<filename> blocks safely into shared workspace
        for fname, body in extract_workspace_blocks(response.content):
            try:
                saved_ws = await write_workspace_file(
                    db=self._db,
                    settings=self._settings,
                    room_id=room_id,
                    filename=fname,
                    author_agent=agent.agent_id,
                    content=body,
                )
                await self._emit(room_id, "workspace_updated", saved_ws.model_dump())
            except WorkspaceSecurityError:
                continue

        return response.content

    async def _record_system_note(
        self, room_id: str, round_no: int, content: str
    ) -> None:
        msg = await self._db.add_message(
            room_id=room_id,
            round_no=round_no,
            phase=DebatePhase.SYSTEM,
            sender_type="system",
            content=content,
        )
        await self._emit(room_id, "message_complete", msg.model_dump())


def _pick_synthesizer(
    preferred_id: str, agents: list[AgentConfigInternal]
) -> AgentConfigInternal:
    # Prefer the configured synthesizer if it is not blocked in bridge mode.
    for agent in agents:
        if agent.agent_id == preferred_id:
            return agent
    for agent in agents:
        if agent.mode != AgentMode.BRIDGE:
            return agent
    return agents[0]
