"""Application settings, loaded from the environment and an optional .env file."""
from __future__ import annotations

import shutil
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DATA_DIR = PROJECT_ROOT / "sample_data"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

BUYER_NAME = "Larkspur Retail Private Limited"
BUYER_TAX_ID = "29DEMOB0000B1Z4"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_mode: Literal["local", "hosted"] = "local"
    auto_seed: bool = True

    llm_provider: Literal["gemini", "none"] = "gemini"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.6-flash"
    # Tried once, through the same usage gate, when the main model is overloaded, slow or
    # out of free quota. Free-tier limits are per model, so a second model often still
    # answers. Leave empty to disable.
    gemini_fallback_model: str = "gemini-3.5-flash"
    max_gemini_calls_per_day: int = 30
    # Smooths bursts, such as many uploads at once, so they cannot all reach Google together.
    max_gemini_calls_per_minute: int = 5
    # How long a document may wait for a per-minute slot before the local parser reads it
    # instead. Waiting keeps a batch of uploads on Gemini; it never applies to the daily limit.
    gemini_queue_wait_seconds: int = 75
    gemini_timeout_seconds: int = 45
    # Only tests set this, to point the real SDK at a local mock server.
    gemini_base_url: str | None = None

    database_url: str = ""
    data_dir: Path = PROJECT_ROOT / "data"

    # local: a folder on disk. database: inside the app's database, so a host with a
    # temporary disk loses nothing. supabase: a private Supabase Storage bucket.
    storage_backend: Literal["local", "database", "supabase"] = "local"
    supabase_url: str = ""
    supabase_service_key: SecretStr | None = None
    supabase_bucket: str = "invoices"

    max_upload_mb: int = 10
    max_pdf_pages: int = 20

    app_access_password: SecretStr | None = None
    session_secret: SecretStr | None = None
    session_hours: int = 12
    uploads_per_minute: int = 12
    uploads_per_day: int = 200

    default_tolerance_pct: Decimal = Decimal("2.00")
    allow_demo_reset: bool = True

    tesseract_cmd: str = ""

    @field_validator(
        "gemini_api_key", "app_access_password", "session_secret", "supabase_service_key",
        mode="before",
    )
    @classmethod
    def _blank_secret_is_none(cls, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value

    @property
    def resolved_database_url(self) -> str:
        if self.database_url.strip():
            url = self.database_url.strip()
            # Hosts hand out postgres:// URLs; SQLAlchemy needs the driver named.
            if url.startswith("postgres://"):
                url = "postgresql+psycopg://" + url[len("postgres://"):]
            elif url.startswith("postgresql://"):
                url = "postgresql+psycopg://" + url[len("postgresql://"):]
            return url
        return f"sqlite:///{self.data_dir / 'invoiceai.db'}"

    @property
    def documents_dir(self) -> Path:
        return self.data_dir / "documents"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def gemini_configured(self) -> bool:
        return self.llm_provider == "gemini" and self.gemini_api_key is not None

    @property
    def access_control_enabled(self) -> bool:
        return self.app_access_password is not None

    @property
    def tesseract_path(self) -> str | None:
        if self.tesseract_cmd.strip():
            return self.tesseract_cmd.strip()
        bundled = PROJECT_ROOT / ".tools" / "conda" / "bin" / "tesseract"
        if bundled.exists():
            return str(bundled)
        return shutil.which("tesseract")


@lru_cache
def get_settings() -> Settings:
    return Settings()
