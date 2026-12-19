"""Application settings loaded from environment / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = "postgresql://nexq:nexq_secret_pass@localhost:5433/nexq"
    DB_POOL_MIN_SIZE: int = 1
    DB_POOL_MAX_SIZE: int = 60
    SECRET_KEY: str = "nexq-dev-secret-key-please-rotate-in-production-2026-abcdef123456"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440
    QR_EXPIRY_MINUTES: int = 120
    MODELS_DIR: str = str(ROOT_DIR / "models")
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def models_path(self) -> Path:
        p = Path(self.MODELS_DIR)
        if not p.is_absolute():
            p = (ROOT_DIR / "backend" / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
