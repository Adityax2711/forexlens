"""Application settings, loaded from environment variables (see ../../.env.example)."""
import os
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_database_url() -> str:
    # Support common Vercel/Neon Postgres env vars automatically when DATABASE_URL is unset/blank.
    for key in ("POSTGRES_URL", "POSTGRES_PRISMA_URL", "POSTGRES_URL_NON_POOLING", "NEON_DATABASE_URL"):
        val = os.environ.get(key, "").strip()
        if val:
            return val
    # Vercel serverless filesystems are read-only outside /tmp; use /tmp until Postgres is configured.
    if os.environ.get("VERCEL"):
        return "sqlite:////tmp/forexlens.db"
    return "sqlite:///./forexlens_dev.db"


def _default_upload_dir() -> str:
    if os.environ.get("VERCEL"):
        return "/tmp/forexlens_uploads"
    return "./uploads"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ForexLens API"
    environment: str = "development"  # development | test | production
    api_prefix: str = "/api/v1"

    # --- database / cache ---
    database_url: str = _default_database_url()
    redis_url: str | None = None  # when unset/unreachable an in-process cache is used

    # --- security ---
    require_auth: bool = False  # False = open workspace mode (no sign-in required)
    secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 60 * 8
    jwt_algorithm: str = "HS256"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    rate_limit_per_minute: int = 120  # general API limit per client
    auth_rate_limit_per_minute: int = 10  # login/register limit per client

    # --- exchange-rate providers ---
    rate_provider: str = "frankfurter"  # frankfurter | exchangerate_api | demo
    frankfurter_base_url: str = "https://api.frankfurter.dev/v1"
    exchangerate_api_key: str | None = None
    rate_cache_ttl_seconds: int = 900
    rate_stale_after_hours: int = 72  # warn if reference data older than this
    http_timeout_seconds: float = 8.0
    # When live providers fail, fall back to labelled demo rates (never silently).
    allow_demo_rate_fallback: bool = False

    # --- AI provider ---
    llm_provider: str = "none"  # none | gemini | openai
    llm_model: str | None = None
    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    rag_top_k: int = 4

    # --- seed ---
    seed_on_startup: bool = True
    fee_data_stale_after_days: int = 180

    # --- document intelligence (Phase 2) ---
    upload_dir: str = _default_upload_dir()
    max_upload_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    document_retention_days: int = 7
    ocr_tesseract_cmd: str | None = None

    @field_validator("database_url")
    @classmethod
    def _normalize_db_url(cls, v: str) -> str:
        url = (v or "").strip() or _default_database_url()
        # Normalize standard Postgres URLs from Neon/Supabase/Vercel to SQLAlchemy's psycopg v3 driver.
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @field_validator("cors_origins")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production and s.secret_key == "change-me-in-production":
        raise RuntimeError("SECRET_KEY must be set to a strong random value in production")
    return s
