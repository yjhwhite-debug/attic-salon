from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from app.config import Settings
from app.models import (
    AgentConfigPublic,
    AgentConfigUpdate,
    AgentMode,
    AgentProvider,
    DebatePhase,
    MessageRecord,
    RoomStatus,
    RoomSummary,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex[:16]


@dataclass(slots=True)
class AgentConfigInternal:
    agent_id: str
    display_name: str
    role_title: str
    persona_prompt: str
    mode: AgentMode
    provider: AgentProvider
    model_name: str
    base_url: str
    api_key: str
    enabled: bool
    sort_order: int

    def to_public(self) -> AgentConfigPublic:
        return AgentConfigPublic(
            agent_id=self.agent_id,
            display_name=self.display_name,
            role_title=self.role_title,
            persona_prompt=self.persona_prompt,
            mode=self.mode,
            provider=self.provider,
            model_name=self.model_name,
            base_url=self.base_url,
            has_api_key=bool(self.api_key.strip()),
            enabled=self.enabled,
            sort_order=self.sort_order,
        )


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS rooms (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    topic TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'idle',
    max_rounds INTEGER NOT NULL DEFAULT 2,
    current_round INTEGER NOT NULL DEFAULT 0,
    token_budget INTEGER NOT NULL DEFAULT 50000,
    used_tokens INTEGER NOT NULL DEFAULT 0,
    synthesizer_agent TEXT NOT NULL DEFAULT 'gemini',
    final_result_md TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    round_no INTEGER NOT NULL DEFAULT 0,
    phase TEXT NOT NULL,
    sender_type TEXT NOT NULL,
    agent_id TEXT,
    content TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_room_created
    ON messages(room_id, created_at);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    content,
    room_id UNINDEXED,
    message_id UNINDEXED,
    tokenize = 'unicode61'
);

CREATE TRIGGER IF NOT EXISTS trg_messages_ai AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(content, room_id, message_id)
    VALUES (new.content, new.room_id, new.id);
END;

CREATE TRIGGER IF NOT EXISTS trg_messages_ad AFTER DELETE ON messages BEGIN
    DELETE FROM messages_fts WHERE message_id = old.id;
END;

CREATE TABLE IF NOT EXISTS agent_configs (
    agent_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    role_title TEXT NOT NULL,
    persona_prompt TEXT NOT NULL,
    mode TEXT NOT NULL,
    provider TEXT NOT NULL,
    model_name TEXT NOT NULL DEFAULT '',
    base_url TEXT NOT NULL DEFAULT '',
    api_key TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_logs (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL,
    model_name TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_usage_room ON usage_logs(room_id);

-- Phase 3 forward-compatible tables (created now to avoid later schema churn)
CREATE TABLE IF NOT EXISTS workspace_files (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    author_agent TEXT NOT NULL,
    content TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_workspace_room_file
    ON workspace_files(room_id, filename, version);

CREATE TABLE IF NOT EXISTS attachments (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    storage_path TEXT NOT NULL,
    extracted_text TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class Database:
    """Lightweight async SQLite repository optimized for low-memory NAS operation."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not initialized. Call connect() first.")
        return self._conn

    async def connect(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(str(self._db_path))
        self._conn.row_factory = aiosqlite.Row
        await self._conn.executescript(SCHEMA_SQL)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def seed_default_agents(self, settings: Settings) -> None:
        now = utc_now_iso()
        defaults = [
            (
                "gemini",
                "제미나이",
                "구조화 분석 · 논리 검증",
                (
                    "당신은 '제미나이(Gemini)'입니다. 문제를 구조적으로 분해하고, "
                    "근거·수치·논리적 허점을 꼼꼼하게 검증하며, 실행 가능한 핵심 결론으로 정리하는 역할을 맡습니다."
                ),
                settings.gemini_mode,
                AgentProvider.GEMINI.value,
                settings.gemini_model,
                settings.gemini_base_url,
                settings.gemini_api_key,
                1,
                1,
                now,
            ),
            (
                "muse",
                "뮤즈",
                "창의적 대안 · 반론 탐색",
                (
                    "당신은 '뮤즈(Meta Muse)'입니다. 당연하게 여겨지는 전제에 의문을 제기하고, "
                    "참신한 대안과 놓치기 쉬운 엣지케이스·트레이드오프를 날카롭게 제시하는 역할을 맡습니다."
                ),
                settings.muse_mode,
                AgentProvider.OPENAI_COMPAT.value,
                settings.muse_model,
                settings.muse_base_url,
                settings.muse_api_key,
                1,
                2,
                now,
            ),
            (
                "pickle",
                "피클",
                "현실 실행성 · 사용자 관점",
                (
                    "당신은 '피클(Pickle)'입니다. 실제 사용자 생활과 실행 현장의 관점에서 "
                    "비용·시간·번거로움·현실적 제약을 점검하고 바로 써먹을 수 있는 실용적 보완책을 제안합니다."
                ),
                settings.pickle_mode,
                AgentProvider.OPENAI_COMPAT.value
                if settings.pickle_api_key
                else AgentProvider.BRIDGE.value,
                settings.pickle_model,
                settings.pickle_base_url,
                settings.pickle_api_key,
                1,
                3,
                now,
            ),
        ]
        for row in defaults:
            await self.conn.execute(
                """
                INSERT OR IGNORE INTO agent_configs (
                    agent_id, display_name, role_title, persona_prompt,
                    mode, provider, model_name, base_url, api_key,
                    enabled, sort_order, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )
        await self.conn.commit()

    # ---------- Agent Configs ----------

    async def list_agents(self, enabled_only: bool = False) -> list[AgentConfigInternal]:
        query = "SELECT * FROM agent_configs"
        if enabled_only:
            query += " WHERE enabled = 1"
        query += " ORDER BY sort_order ASC, agent_id ASC"
        async with self.conn.execute(query) as cur:
            rows = await cur.fetchall()
        return [self._row_to_agent(r) for r in rows]

    async def get_agent(self, agent_id: str) -> AgentConfigInternal | None:
        async with self.conn.execute(
            "SELECT * FROM agent_configs WHERE agent_id = ?", (agent_id,)
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_agent(row) if row else None

    async def update_agent(
        self, agent_id: str, patch: AgentConfigUpdate
    ) -> AgentConfigInternal | None:
        existing = await self.get_agent(agent_id)
        if existing is None:
            return None

        updates: dict[str, Any] = {}
        data = patch.model_dump(exclude_unset=True)
        for key, value in data.items():
            if value is None:
                continue
            if key in ("mode", "provider"):
                updates[key] = value.value if hasattr(value, "value") else str(value)
            elif key == "enabled":
                updates[key] = 1 if value else 0
            else:
                updates[key] = value

        if not updates:
            return existing

        updates["updated_at"] = utc_now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [agent_id]
        await self.conn.execute(
            f"UPDATE agent_configs SET {set_clause} WHERE agent_id = ?", params
        )
        await self.conn.commit()
        return await self.get_agent(agent_id)

    @staticmethod
    def _row_to_agent(row: aiosqlite.Row) -> AgentConfigInternal:
        return AgentConfigInternal(
            agent_id=row["agent_id"],
            display_name=row["display_name"],
            role_title=row["role_title"],
            persona_prompt=row["persona_prompt"],
            mode=AgentMode(row["mode"]),
            provider=AgentProvider(row["provider"]),
            model_name=row["model_name"],
            base_url=row["base_url"],
            api_key=row["api_key"],
            enabled=bool(row["enabled"]),
            sort_order=int(row["sort_order"]),
        )

    # ---------- Rooms ----------

    async def create_room(
        self,
        *,
        title: str,
        topic: str,
        max_rounds: int,
        token_budget: int,
        synthesizer_agent: str,
    ) -> RoomSummary:
        room_id = new_id()
        now = utc_now_iso()
        await self.conn.execute(
            """
            INSERT INTO rooms (
                id, title, topic, status, max_rounds, current_round,
                token_budget, used_tokens, synthesizer_agent, final_result_md,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 0, ?, 0, ?, NULL, ?, ?)
            """,
            (
                room_id,
                title,
                topic,
                RoomStatus.IDLE.value,
                max_rounds,
                token_budget,
                synthesizer_agent,
                now,
                now,
            ),
        )
        await self.conn.commit()
        room = await self.get_room(room_id)
        assert room is not None
        return room

    async def get_room(self, room_id: str) -> RoomSummary | None:
        async with self.conn.execute(
            "SELECT * FROM rooms WHERE id = ?", (room_id,)
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_room(row) if row else None

    async def list_rooms(
        self, query_text: str | None = None, limit: int = 50
    ) -> list[RoomSummary]:
        if query_text and query_text.strip():
            q = query_text.strip()
            like = f"%{q}%"
            # Combine title/topic LIKE match with FTS5 message search
            sql = """
            SELECT DISTINCT r.*
            FROM rooms r
            LEFT JOIN messages_fts f ON f.room_id = r.id
            WHERE r.title LIKE ? OR r.topic LIKE ? OR r.id IN (
                SELECT room_id FROM messages_fts WHERE messages_fts MATCH ?
            )
            ORDER BY r.updated_at DESC
            LIMIT ?
            """
            # Escape double quotes for safe FTS5 phrase matching
            fts_query = '"' + q.replace('"', '""') + '"'
            async with self.conn.execute(sql, (like, like, fts_query, limit)) as cur:
                rows = await cur.fetchall()
        else:
            async with self.conn.execute(
                "SELECT * FROM rooms ORDER BY updated_at DESC LIMIT ?", (limit,)
            ) as cur:
                rows = await cur.fetchall()
        return [self._row_to_room(r) for r in rows]

    async def update_room_state(
        self,
        room_id: str,
        *,
        status: RoomStatus | None = None,
        current_round: int | None = None,
        max_rounds: int | None = None,
        used_tokens_delta: int = 0,
        final_result_md: str | None = None,
    ) -> RoomSummary | None:
        sets: list[str] = ["updated_at = ?"]
        params: list[Any] = [utc_now_iso()]

        if status is not None:
            sets.append("status = ?")
            params.append(status.value)
        if current_round is not None:
            sets.append("current_round = ?")
            params.append(current_round)
        if max_rounds is not None:
            sets.append("max_rounds = ?")
            params.append(max_rounds)
        if used_tokens_delta:
            sets.append("used_tokens = used_tokens + ?")
            params.append(used_tokens_delta)
        if final_result_md is not None:
            sets.append("final_result_md = ?")
            params.append(final_result_md)

        params.append(room_id)
        await self.conn.execute(
            f"UPDATE rooms SET {', '.join(sets)} WHERE id = ?", params
        )
        await self.conn.commit()
        return await self.get_room(room_id)

    async def delete_room(self, room_id: str) -> bool:
        cur = await self.conn.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
        await self.conn.commit()
        return cur.rowcount > 0

    @staticmethod
    def _row_to_room(row: aiosqlite.Row) -> RoomSummary:
        return RoomSummary(
            id=row["id"],
            title=row["title"],
            topic=row["topic"],
            status=RoomStatus(row["status"]),
            max_rounds=int(row["max_rounds"]),
            current_round=int(row["current_round"]),
            token_budget=int(row["token_budget"]),
            used_tokens=int(row["used_tokens"]),
            synthesizer_agent=row["synthesizer_agent"],
            final_result_md=row["final_result_md"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # ---------- Messages & Usage ----------

    async def add_message(
        self,
        *,
        room_id: str,
        round_no: int,
        phase: DebatePhase,
        sender_type: str,
        content: str,
        agent_id: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> MessageRecord:
        msg_id = new_id()
        now = utc_now_iso()
        await self.conn.execute(
            """
            INSERT INTO messages (
                id, room_id, round_no, phase, sender_type, agent_id,
                content, input_tokens, output_tokens, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                room_id,
                round_no,
                phase.value,
                sender_type,
                agent_id,
                content,
                input_tokens,
                output_tokens,
                now,
            ),
        )
        await self.conn.execute(
            "UPDATE rooms SET updated_at = ? WHERE id = ?", (now, room_id)
        )
        await self.conn.commit()
        return MessageRecord(
            id=msg_id,
            room_id=room_id,
            round_no=round_no,
            phase=phase,
            sender_type=sender_type,  # type: ignore[arg-type]
            agent_id=agent_id,
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            created_at=now,
        )

    async def list_messages(self, room_id: str) -> list[MessageRecord]:
        async with self.conn.execute(
            "SELECT * FROM messages WHERE room_id = ? ORDER BY rowid ASC",
            (room_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            MessageRecord(
                id=r["id"],
                room_id=r["room_id"],
                round_no=int(r["round_no"]),
                phase=DebatePhase(r["phase"]),
                sender_type=r["sender_type"],
                agent_id=r["agent_id"],
                content=r["content"],
                input_tokens=int(r["input_tokens"]),
                output_tokens=int(r["output_tokens"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    async def log_usage(
        self,
        *,
        room_id: str,
        agent_id: str,
        model_name: str,
        input_tokens: int,
        output_tokens: int,
        estimated_cost_usd: float,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO usage_logs (
                id, room_id, agent_id, model_name,
                input_tokens, output_tokens, estimated_cost_usd, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id(),
                room_id,
                agent_id,
                model_name,
                input_tokens,
                output_tokens,
                estimated_cost_usd,
                utc_now_iso(),
            ),
        )
        await self.conn.commit()

    # ---------- App Settings (Bridge Token) ----------

    async def get_setting(self, key: str) -> str | None:
        async with self.conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,)
        ) as cur:
            row = await cur.fetchone()
        return str(row["value"]) if row else None

    async def set_setting(self, key: str, value: str) -> None:
        now = utc_now_iso()
        await self.conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, now),
        )
        await self.conn.commit()

    async def ensure_bridge_token(self, env_token: str = "") -> str:
        if env_token.strip():
            await self.set_setting("bridge_token", env_token.strip())
            return env_token.strip()
        existing = await self.get_setting("bridge_token")
        if existing:
            return existing
        import secrets

        token = f"attic_{secrets.token_urlsafe(24)}"
        await self.set_setting("bridge_token", token)
        return token

    async def rotate_bridge_token(self) -> str:
        import secrets

        token = f"attic_{secrets.token_urlsafe(24)}"
        await self.set_setting("bridge_token", token)
        return token

    async def ensure_session_secret(self) -> str:
        existing = await self.get_setting("session_secret")
        if existing:
            return existing
        import secrets

        secret = secrets.token_hex(32)
        await self.set_setting("session_secret", secret)
        return secret

    # ---------- Attachments ----------

    async def add_attachment(
        self,
        *,
        att_id: str,
        room_id: str,
        filename: str,
        mime_type: str,
        size_bytes: int,
        storage_path: str,
        extracted_text: str | None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        await self.conn.execute(
            """
            INSERT INTO attachments (
                id, room_id, filename, mime_type, size_bytes,
                storage_path, extracted_text, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                att_id,
                room_id,
                filename,
                mime_type,
                size_bytes,
                storage_path,
                extracted_text,
                now,
            ),
        )
        await self.conn.commit()
        return {
            "id": att_id,
            "room_id": room_id,
            "filename": filename,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "storage_path": storage_path,
            "extracted_text": extracted_text,
            "created_at": now,
        }

    async def list_attachments(self, room_id: str) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT * FROM attachments WHERE room_id = ? ORDER BY created_at ASC",
            (room_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_attachment(self, room_id: str, att_id: str) -> dict[str, Any] | None:
        async with self.conn.execute(
            "SELECT * FROM attachments WHERE room_id = ? AND id = ?",
            (room_id, att_id),
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def delete_attachment(self, room_id: str, att_id: str) -> dict[str, Any] | None:
        existing = await self.get_attachment(room_id, att_id)
        if existing is None:
            return None
        await self.conn.execute(
            "DELETE FROM attachments WHERE room_id = ? AND id = ?",
            (room_id, att_id),
        )
        await self.conn.commit()
        return existing

    # ---------- Shared Workspace Files ----------

    async def save_workspace_file(
        self,
        *,
        room_id: str,
        filename: str,
        author_agent: str,
        content: str,
    ) -> dict[str, Any]:
        async with self.conn.execute(
            """
            SELECT COALESCE(MAX(version), 0) AS max_v
            FROM workspace_files
            WHERE room_id = ? AND filename = ?
            """,
            (room_id, filename),
        ) as cur:
            row = await cur.fetchone()
        next_version = int(row["max_v"]) + 1 if row else 1

        file_id = new_id()
        now = utc_now_iso()
        await self.conn.execute(
            """
            INSERT INTO workspace_files (
                id, room_id, filename, version, author_agent, content, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (file_id, room_id, filename, next_version, author_agent, content, now),
        )
        await self.conn.commit()
        return {
            "id": file_id,
            "room_id": room_id,
            "filename": filename,
            "version": next_version,
            "author_agent": author_agent,
            "content": content,
            "updated_at": now,
        }

    async def list_workspace_latest(self, room_id: str) -> list[dict[str, Any]]:
        sql = """
        SELECT wf.*
        FROM workspace_files wf
        INNER JOIN (
            SELECT filename, MAX(version) AS max_v
            FROM workspace_files
            WHERE room_id = ?
            GROUP BY filename
        ) latest
            ON wf.filename = latest.filename AND wf.version = latest.max_v
        WHERE wf.room_id = ?
        ORDER BY wf.updated_at DESC
        """
        async with self.conn.execute(sql, (room_id, room_id)) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def list_workspace_versions(
        self, room_id: str, filename: str
    ) -> list[dict[str, Any]]:
        async with self.conn.execute(
            """
            SELECT * FROM workspace_files
            WHERE room_id = ? AND filename = ?
            ORDER BY version DESC
            """,
            (room_id, filename),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def get_workspace_file(
        self, room_id: str, filename: str, version: int | None = None
    ) -> dict[str, Any] | None:
        if version is not None:
            sql = """
            SELECT * FROM workspace_files
            WHERE room_id = ? AND filename = ? AND version = ?
            """
            params: tuple[Any, ...] = (room_id, filename, version)
        else:
            sql = """
            SELECT * FROM workspace_files
            WHERE room_id = ? AND filename = ?
            ORDER BY version DESC LIMIT 1
            """
            params = (room_id, filename)
        async with self.conn.execute(sql, params) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None
