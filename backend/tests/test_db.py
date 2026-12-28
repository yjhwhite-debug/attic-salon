from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.db import Database
from app.models import AgentConfigUpdate, AgentMode, DebatePhase


async def test_seed_agents_and_secret_masking(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        gemini_api_key="super-secret-gemini-key",
        gemini_mode="api",
        muse_mode="mock",
        pickle_mode="bridge",
    )
    db = Database(settings.db_path)
    await db.connect()
    try:
        await db.seed_default_agents(settings)
        agents = await db.list_agents()
        assert [a.agent_id for a in agents] == ["gemini", "muse", "pickle"]

        gemini_pub = agents[0].to_public()
        assert gemini_pub.has_api_key is True
        assert "super-secret" not in gemini_pub.model_dump_json()

        updated = await db.update_agent(
            "pickle", AgentConfigUpdate(mode=AgentMode.MOCK, display_name="피클 프로")
        )
        assert updated is not None
        assert updated.mode == AgentMode.MOCK
        assert updated.display_name == "피클 프로"
    finally:
        await db.close()


async def test_room_crud_and_fts5_search(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    await db.connect()
    try:
        room = await db.create_room(
            title="시놀로지 도커 전략",
            topic="DS216+II에서 가벼운 채팅 서버 돌리기",
            max_rounds=2,
            token_budget=50000,
            synthesizer_agent="gemini",
        )
        await db.add_message(
            room_id=room.id,
            round_no=1,
            phase=DebatePhase.PROPOSAL,
            sender_type="agent",
            agent_id="gemini",
            content="SQLite WAL 모드와 단일 컨테이너 구성이 메모리 절약에 유리합니다.",
        )

        # Search by message body via FTS5
        found = await db.list_rooms(query_text="WAL")
        assert len(found) == 1
        assert found[0].id == room.id

        # Search by title
        found_title = await db.list_rooms(query_text="시놀로지")
        assert len(found_title) == 1

        # Cascade delete
        assert await db.delete_room(room.id) is True
        assert await db.get_room(room.id) is None
        assert await db.list_messages(room.id) == []
    finally:
        await db.close()
