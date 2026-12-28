from __future__ import annotations

import asyncio
from pathlib import Path

from app.agents.bridge import BridgeCoordinator
from app.agents.registry import AdapterRegistry
from app.config import Settings
from app.db import Database
from app.models import AgentConfigUpdate, AgentMode, DebatePhase, RoomStatus
from app.orchestrator.broadcaster import RoomEventBroadcaster
from app.orchestrator.engine import DebateOrchestrator


async def _wait_for_status(
    db: Database, room_id: str, targets: set[RoomStatus], timeout: float = 5.0
) -> RoomStatus:
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        room = await db.get_room(room_id)
        assert room is not None
        if room.status in targets:
            return room.status
        await asyncio.sleep(0.02)
    room = await db.get_room(room_id)
    raise AssertionError(
        f"Timed out waiting for {targets}; last status={room.status if room else None}"
    )


async def test_two_round_mock_debate_reaches_synthesis(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        default_turn_cooldown_sec=0.0,
        gemini_mode="mock",
        muse_mode="mock",
        pickle_mode="mock",
    )
    db = Database(settings.db_path)
    await db.connect()
    await db.seed_default_agents(settings)
    bridge = BridgeCoordinator()
    broadcaster = RoomEventBroadcaster()
    registry = AdapterRegistry(settings, bridge, mock_chunk_delay_sec=0.0)
    orch = DebateOrchestrator(
        db=db,
        settings=settings,
        registry=registry,
        bridge=bridge,
        broadcaster=broadcaster,
    )

    try:
        room = await db.create_room(
            title="주말 여행지 선정",
            topic="초등학생 아이와 1박 2일 강원도 여행 코스 추천",
            max_rounds=2,
            token_budget=50000,
            synthesizer_agent="gemini",
        )
        await db.add_message(
            room_id=room.id,
            round_no=0,
            phase=DebatePhase.USER_QUERY,
            sender_type="user",
            content=room.topic,
        )

        await orch.start_debate(room.id)
        status = await _wait_for_status(db, room.id, {RoomStatus.DONE})
        assert status == RoomStatus.DONE

        final_room = await db.get_room(room.id)
        assert final_room is not None
        assert final_room.current_round == 2
        assert final_room.used_tokens > 0
        assert final_room.final_result_md is not None
        assert "## 최종 합의 결론" in final_room.final_result_md

        msgs = await db.list_messages(room.id)
        # 1 user query + 3 Round 1 proposals + 3 Round 2 critiques + 1 synthesis = 8
        assert len(msgs) == 8
        assert [m.phase for m in msgs] == [
            DebatePhase.USER_QUERY,
            DebatePhase.PROPOSAL,
            DebatePhase.PROPOSAL,
            DebatePhase.PROPOSAL,
            DebatePhase.CRITIQUE,
            DebatePhase.CRITIQUE,
            DebatePhase.CRITIQUE,
            DebatePhase.SYNTHESIS,
        ]
    finally:
        await orch.shutdown()
        await db.close()


async def test_hybrid_bridge_reply_and_skip(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        default_turn_cooldown_sec=0.0,
        default_bridge_timeout_sec=10,
        gemini_mode="mock",
        muse_mode="mock",
        pickle_mode="bridge",
    )
    db = Database(settings.db_path)
    await db.connect()
    await db.seed_default_agents(settings)
    bridge = BridgeCoordinator()
    broadcaster = RoomEventBroadcaster()
    registry = AdapterRegistry(settings, bridge, mock_chunk_delay_sec=0.0)
    orch = DebateOrchestrator(
        db=db,
        settings=settings,
        registry=registry,
        bridge=bridge,
        broadcaster=broadcaster,
    )

    try:
        room = await db.create_room(
            title="하이브리드 테스트",
            topic="집 NAS 백업 전략 추천",
            max_rounds=2,
            token_budget=50000,
            synthesizer_agent="gemini",
        )
        await db.add_message(
            room_id=room.id,
            round_no=0,
            phase=DebatePhase.USER_QUERY,
            sender_type="user",
            content=room.topic,
        )

        await orch.start_debate(room.id)

        # Round 1: Pickle enters WAITING_FOR_BRIDGE
        await _wait_for_status(db, room.id, {RoomStatus.WAITING_FOR_BRIDGE})
        pending = bridge.get_pending(room.id)
        assert pending is not None
        assert pending.agent_id == "pickle"
        assert pending.round_no == 1

        # Submit Pickle's Round 1 reply via bridge
        assert await orch.submit_bridge_reply(
            room.id, "pickle", "피클 의견: Hyper Backup과 주간 자동 스냅샷을 병행하세요."
        )

        # Round 2: Pickle enters WAITING_FOR_BRIDGE again; this time skip it
        deadline = asyncio.get_event_loop().time() + 5.0
        pending2 = None
        while asyncio.get_event_loop().time() < deadline:
            cand = bridge.get_pending(room.id)
            if cand is not None and cand.round_no == 2:
                pending2 = cand
                break
            await asyncio.sleep(0.02)
        assert pending2 is not None
        assert pending2.round_no == 2
        assert await orch.skip_bridge(room.id, "pickle")

        await _wait_for_status(db, room.id, {RoomStatus.DONE})
        msgs = await db.list_messages(room.id)
        pickle_msgs = [m for m in msgs if m.agent_id == "pickle"]
        system_msgs = [m for m in msgs if m.sender_type == "system"]
        assert len(pickle_msgs) == 1
        assert "Hyper Backup" in pickle_msgs[0].content
        assert any("건너뜀" in m.content for m in system_msgs)
    finally:
        await orch.shutdown()
        await db.close()


async def test_token_budget_guardrail_pauses_debate(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        default_turn_cooldown_sec=0.0,
        gemini_mode="mock",
        muse_mode="mock",
        pickle_mode="mock",
    )
    db = Database(settings.db_path)
    await db.connect()
    await db.seed_default_agents(settings)
    bridge = BridgeCoordinator()
    broadcaster = RoomEventBroadcaster()
    registry = AdapterRegistry(settings, bridge, mock_chunk_delay_sec=0.0)
    orch = DebateOrchestrator(
        db=db,
        settings=settings,
        registry=registry,
        bridge=bridge,
        broadcaster=broadcaster,
    )

    try:
        # Very low budget so the guardrail triggers mid-debate
        room = await db.create_room(
            title="예산 가드레일 테스트",
            topic="토큰 예산 초과 시 자동 일시정지 검증",
            max_rounds=3,
            token_budget=100,
            synthesizer_agent="gemini",
        )
        await db.add_message(
            room_id=room.id,
            round_no=0,
            phase=DebatePhase.USER_QUERY,
            sender_type="user",
            content=room.topic,
        )

        await orch.start_debate(room.id)
        await _wait_for_status(db, room.id, {RoomStatus.PAUSED})

        # User can jump straight to final synthesis even while paused!
        await orch.synthesize_now(room.id)
        await _wait_for_status(db, room.id, {RoomStatus.DONE})

        msgs = await db.list_messages(room.id)
        assert any("토큰 예산" in m.content for m in msgs if m.sender_type == "system")
        assert any(m.phase == DebatePhase.SYNTHESIS for m in msgs)
    finally:
        await orch.shutdown()
        await db.close()
