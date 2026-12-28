from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class RoomStatus(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    WAITING_FOR_BRIDGE = "waiting_for_bridge"
    PAUSED = "paused"
    SYNTHESIZING = "synthesizing"
    DONE = "done"
    ERROR = "error"


class DebatePhase(StrEnum):
    USER_QUERY = "user_query"
    USER_INTERJECTION = "user_interjection"
    PROPOSAL = "proposal"
    CRITIQUE = "critique"
    SYNTHESIS = "synthesis"
    SYSTEM = "system"


class AgentMode(StrEnum):
    API = "api"
    BRIDGE = "bridge"
    MOCK = "mock"


class AgentProvider(StrEnum):
    GEMINI = "gemini"
    OPENAI_COMPAT = "openai_compat"
    BRIDGE = "bridge"


class AgentConfigPublic(BaseModel):
    agent_id: str
    display_name: str
    role_title: str
    persona_prompt: str
    mode: AgentMode
    provider: AgentProvider
    model_name: str
    base_url: str
    has_api_key: bool
    enabled: bool
    sort_order: int


class AgentConfigUpdate(BaseModel):
    display_name: str | None = None
    role_title: str | None = None
    persona_prompt: str | None = None
    mode: AgentMode | None = None
    provider: AgentProvider | None = None
    model_name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    enabled: bool | None = None


class RoomCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    topic: str = Field(..., min_length=1, max_length=8000)
    max_rounds: int | None = Field(default=None, ge=1, le=5)
    token_budget: int | None = Field(default=None, ge=1000, le=500000)
    synthesizer_agent: str | None = Field(default=None)
    auto_start: bool = Field(default=True)


class MessageRecord(BaseModel):
    id: str
    room_id: str
    round_no: int
    phase: DebatePhase
    sender_type: Literal["user", "agent", "system"]
    agent_id: str | None = None
    content: str
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: str


class BridgePendingState(BaseModel):
    room_id: str
    agent_id: str
    round_no: int
    phase: DebatePhase
    prompt_text: str
    timeout_sec: int


class RoomSummary(BaseModel):
    id: str
    title: str
    topic: str
    status: RoomStatus
    max_rounds: int
    current_round: int
    token_budget: int
    used_tokens: int
    synthesizer_agent: str
    final_result_md: str | None = None
    created_at: str
    updated_at: str


class RoomDetail(RoomSummary):
    messages: list[MessageRecord] = Field(default_factory=list)
    pending_bridge: BridgePendingState | None = None


class InterjectRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)
    resume_if_paused: bool = True


class FollowUpRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=8000)
    max_rounds: int | None = Field(default=None, ge=1, le=5)


class BridgeReplyRequest(BaseModel):
    agent_id: str = Field(default="pickle")
    content: str = Field(..., min_length=1, max_length=16000)


class AttachmentRecord(BaseModel):
    id: str
    room_id: str
    filename: str
    mime_type: str
    size_bytes: int
    is_image: bool = False
    extracted_preview: str | None = None
    created_at: str


class WorkspaceFileRecord(BaseModel):
    id: str
    room_id: str
    filename: str
    version: int
    author_agent: str
    content: str
    updated_at: str


class WorkspaceFileWriteRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., max_length=102400)
    author_agent: str = Field(default="user", max_length=40)


class BridgeInfoResponse(BaseModel):
    bridge_token: str
    mcp_path: str = "/mcp"
    pickle_web_path: str = "/agent/pickle"
    pending_rooms: list[BridgePendingState] = Field(default_factory=list)


class DebateEvent(BaseModel):
    event: str
    room_id: str
    data: dict[str, Any]
