"""Application settings (pydantic-settings). Values come from env vars or the repo-root `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]

LlmMode = Literal["live", "replay", "record", "fake"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"),),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    log_json: bool = True

    database_url: str = "postgresql+asyncpg://triage:triage@localhost:5441/triage"
    redis_url: str = "redis://localhost:6391/0"
    celery_queue: str = "triage"
    broker_visibility_timeout: int = 600
    broker_restore_interval: int = 10
    broker_restore_throttle: int = 10
    crash_after_node: str | None = None  # fault injection for the crash-recovery test only

    # Mail
    smtp_host: str = "localhost"
    smtp_port: int = 1125
    support_address: str = "support@calora.example"
    support_name: str = "Calora Services"
    mailpit_api_url: str = "http://localhost:8125"
    imap_enabled: bool = False
    imap_host: str = "localhost"
    imap_port: int = 993
    imap_user: str = ""
    imap_password: SecretStr = SecretStr("")

    # LLM
    llm_mode: LlmMode = "fake"
    anthropic_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    classify_model: str = "anthropic:claude-haiku-5-5"
    reply_model: str = "anthropic:claude-sonnet-5-5"
    judge_model: str = "anthropic:claude-sonnet-5-5"
    cassette_dir: Path = REPO_ROOT / "cassettes"
    cassette_sets: list[str] = Field(default_factory=lambda: ["recorded", "synthetic"])
    llm_timeout_s: float = 60.0
    # How PydanticAI asks for structured output: native JSON-schema output (default), a tool call, or a prompt.
    llm_output_mode: Literal["native", "tool", "prompted"] = "native"

    # Decide / routing
    auto_send_categories: list[str] = Field(
        default_factory=lambda: ["general_question", "maintenance_booking", "invoice_billing"]
    )
    auto_send_threshold: float = 0.85
    repeat_contact_days: int = 7

    # SLA
    demo_mode: bool = False
    sla_review_minutes: int = 240
    sla_urgent_minutes: int = 15
    sla_review_minutes_demo: int = 2
    sla_urgent_seconds_demo: int = 30

    # Privacy
    pii_masking: bool = False
    retention_days: int = 365

    # CRM
    crm_backend: Literal["memory", "salesforce", "dataverse"] = "memory"
    salesforce_instance_url: str = ""
    salesforce_client_id: str = ""
    salesforce_client_secret: SecretStr = SecretStr("")
    salesforce_api_version: str = "v68.0"
    dataverse_url: str = ""
    dataverse_tenant_id: str = ""
    dataverse_client_id: str = ""
    dataverse_client_secret: SecretStr = SecretStr("")

    # Embeddings
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_dim: int = 384
    fastembed_cache_dir: Path = REPO_ROOT / ".cache" / "fastembed"

    # Tracing
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "http://localhost:3101"
    langfuse_ui_url: str = "http://localhost:3101"
    langfuse_project_id: str = "calora-triage"

    # Label review (dev only): editing evals/dataset through the API
    label_editing: bool = False
    label_reviewer: str | None = None  # defaults to the OS user name
    eval_dataset_dir: Path = REPO_ROOT / "evals" / "dataset"
    eval_reports_dir: Path = REPO_ROOT / "evals" / "reports"

    # Web / auth
    admin_password: SecretStr | None = None
    session_secret: SecretStr = SecretStr("dev-only-change-me")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3100"])

    @property
    def sla_review_seconds(self) -> int:
        return self.sla_review_minutes_demo * 60 if self.demo_mode else self.sla_review_minutes * 60

    @property
    def sla_urgent_seconds(self) -> int:
        return self.sla_urgent_seconds_demo if self.demo_mode else self.sla_urgent_minutes * 60

    @property
    def sla_beat_seconds(self) -> int:
        return 30 if self.demo_mode else 300


@lru_cache
def get_settings() -> Settings:
    return Settings()
