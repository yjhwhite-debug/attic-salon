from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

AgentMode = Literal["api", "bridge", "mock"]


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Attic Salon"
    app_env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8000

    data_dir: Path = Field(default=Path("./data"))

    # Debate guardrails
    default_max_rounds: int = Field(default=2, ge=1, le=5)
    hard_max_rounds: int = Field(default=5, ge=1, le=10)
    default_max_tokens_per_turn: int = Field(default=1200, ge=128, le=8192)
    default_turn_cooldown_sec: float = Field(default=0.5, ge=0.0, le=30.0)
    default_session_token_budget: int = Field(default=50000, ge=1000, le=500000)
    default_bridge_timeout_sec: int = Field(default=120, ge=5, le=1800)
    default_synthesizer_agent: str = "gemini"

    # Bridge & Security (Phase 3/4)
    admin_password: str = ""
    session_ttl_hours: int = Field(default=168, ge=1, le=720)
    login_rate_limit_max: int = Field(default=10, ge=3, le=100)
    login_rate_limit_window_sec: int = Field(default=300, ge=10, le=3600)
    bridge_rate_limit_max: int = Field(default=60, ge=5, le=600)
    bridge_rate_limit_window_sec: int = Field(default=60, ge=5, le=3600)
    bridge_token: str = ""
    max_image_bytes: int = 5 * 1024 * 1024       # 5 MB
    max_doc_bytes: int = 10 * 1024 * 1024        # 10 MB
    max_image_dimension: int = 1600
    max_workspace_file_bytes: int = 100 * 1024   # 100 KB

    # Gemini
    gemini_mode: AgentMode = "mock"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"

    # Meta Muse (Meta Model API or OpenRouter)
    muse_mode: AgentMode = "mock"
    muse_api_key: str = ""
    muse_model: str = "muse-spark-1.1"
    muse_base_url: str = "https://api.meta.ai/v1"

    # Pickle (Hybrid bridge by default; optional OpenAI-compatible fallback)
    pickle_mode: AgentMode = "bridge"
    pickle_api_key: str = ""
    pickle_model: str = ""
    pickle_base_url: str = ""

    @property
    def db_path(self) -> Path:
        return self.data_dir / "attic-salon.db"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def workspaces_dir(self) -> Path:
        return self.data_dir / "workspaces"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.workspaces_dir.mkdir(parents=True, exist_ok=True)
