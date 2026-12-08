"""Application settings (pydantic-settings). Values come from env vars or the repo-root `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]

LlmMode = Literal["live", "record", "replay"]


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

    # LLM
    llm_mode: LlmMode = "replay"
    anthropic_api_key: SecretStr | None = None
    # pinned (and deliberately not named ANTHROPIC_BASE_URL) so an ambient base URL from a developer tool is never used
    anthropic_api_url: str = "https://api.anthropic.com"
    classify_model: str = "anthropic:claude-haiku-5-5"
    reply_model: str = "anthropic:claude-sonnet-5-5"
    # Jev (TypeSafe) checks the proposed category with a calibrated probability; off when no key is set
    typesafe_api_key: SecretStr | None = None
    verify_model: str = "typesafe:jev-latest"
    judge_model: str = "anthropic:claude-sonnet-5-5"
    cassette_dir: Path = REPO_ROOT / "cassettes"
    llm_timeout_s: float = 60.0
    # How PydanticAI asks for structured output: native JSON-schema output (default), a tool call, or a prompt.
    llm_output_mode: Literal["native", "tool", "prompted"] = "native"

    # Demo mode: SLA windows 2 min / 30 s and the Play-demo button (policy lives in domain/policy.py)
    demo_mode: bool = False

    # Privacy
    pii_masking: bool = False
    retention_days: int = 365

    # CRM
    crm_backend: Literal["postgres", "salesforce", "dataverse"] = "postgres"
    salesforce_instance_url: str = ""
    salesforce_client_id: str = ""
    salesforce_client_secret: SecretStr = SecretStr("")
    salesforce_api_version: str = "v68.0"
    # optional: only needed when the org has more than one API-only integration user
    salesforce_integration_username: str = ""
    dataverse_url: str = ""
    # safety check: live setup/verify scripts refuse to write unless the connected environment has this name
    dataverse_env_name: str = ""
    dataverse_tenant_id: str = ""
    dataverse_client_id: str = ""
    dataverse_client_secret: SecretStr = SecretStr("")

    # Embeddings
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    fastembed_cache_dir: Path = REPO_ROOT / ".cache" / "fastembed"

    # Tracing (optional): set Langfuse Cloud project keys to enable; nothing is traced without them
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"

    # Label review (dev only): editing evals/dataset through the API
    label_editing: bool = False
    label_reviewer: str | None = None  # defaults to the OS user name
    eval_dataset_dir: Path = REPO_ROOT / "evals" / "dataset"
    eval_reports_dir: Path = REPO_ROOT / "evals" / "reports"

    # Web / auth
    admin_password: SecretStr | None = None
    session_secret: SecretStr = SecretStr("dev-only-change-me")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3100"])


@lru_cache
def get_settings() -> Settings:
    return Settings()
