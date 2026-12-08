"""Central configuration. All secrets come from environment variables only."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), ".env"), extra="ignore", case_sensitive=False
    )

    database_url: str = "postgresql+psycopg://gameforge:gameforge@localhost:55432/gameforge"

    s3_endpoint_url: str | None = "http://localhost:58333"
    s3_public_endpoint_url: str | None = None
    s3_access_key: str = "gameforge"
    s3_secret_key: str = "gameforge-secret"
    s3_bucket: str = "gameforge-artifacts"
    s3_region: str = "us-east-1"

    public_api_url: str = "http://localhost:8800"
    cors_origins: str = "http://localhost:3300,http://localhost:3000"

    llm_provider: str = "auto"
    llm_model: str = "claude-sonnet-5-5"
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_llm_model: str = "gpt-5"

    image_provider: str = "auto"
    image_model: str = "gpt-image-1"
    image_api_key: str | None = None
    image_base_url: str | None = None
    gemini_api_key: str | None = None
    gemini_image_model: str = "gemini-nano-banana-2.1"
    gemini_image_api: str = "interactions"  # interactions | generate_content (legacy models)
    gemini_image_size: str = "1K"
    gemini_image_cost_usd: float = 0.04
    gemini_base_url: str | None = None

    sandbox_mode: str = "docker"
    sandbox_image: str = "gameforge-sandbox:latest"
    sandbox_cpus: float = 2.0
    sandbox_memory: str = "2g"
    sandbox_timeout_seconds: int = 600
    # Directory with pre-installed node deps for SANDBOX_MODE=local
    sandbox_local_deps: str = str(REPO_ROOT / "sandbox")

    worker_concurrency: int = 4
    lease_seconds: int = 90
    max_fix_iterations: int = 3
    workspace_root: str = str(REPO_ROOT / ".data" / "workspaces")

    deploy_provider: str = "local"
    vercel_token: str | None = None
    vercel_team_id: str | None = None
    deploy_s3_bucket: str | None = None
    deploy_s3_public_base_url: str | None = None

    kit_dir: str = str(REPO_ROOT / "packages" / "kit")
    templates_dir: str = str(REPO_ROOT / "packages" / "templates")
    qa_dir: str = str(REPO_ROOT / "qa")

    llm_max_tokens: int = Field(default=16000)

    def model_post_init(self, __context) -> None:  # noqa: ANN001
        # Relative paths in .env are resolved against the repository root, not the process cwd.
        for name in ("workspace_root", "kit_dir", "templates_dir", "qa_dir", "sandbox_local_deps"):
            p = Path(getattr(self, name))
            if not p.is_absolute():
                object.__setattr__(self, name, str((REPO_ROOT / p).resolve()))

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
