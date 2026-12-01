"""
Certivane — Application Settings
Loaded from environment variables. See .env.example for all options.
"""

import os
try:
    from pydantic_settings import BaseSettings
except ImportError:
    from pydantic import BaseModel

    class BaseSettings(BaseModel):  # type: ignore
        def __init__(self, **data):
            env_data = {}
            for field, field_info in self.model_fields.items():
                if field in os.environ:
                    val = os.environ[field]
                    if field_info.annotation is int:
                        try: val = int(val)
                        except ValueError: pass
                    elif field_info.annotation is float:
                        try: val = float(val)
                        except ValueError: pass
                    env_data[field] = val
            env_data.update(data)
            super().__init__(**env_data)
from functools import lru_cache


class Settings(BaseSettings):
    # ── Meta ──
    APP_NAME: str = "Certivane"
    RULES_VERSION: str = "1.0"

    # ── PostgreSQL ──
    POSTGRES_USER: str = "certivane"
    POSTGRES_PASSWORD: str = "CHANGE_ME_IN_PRODUCTION"
    POSTGRES_DB: str = "certivane"
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: int = 5432

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def DATABASE_URL_SYNC(self) -> str:
        return (
            f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    # ── JWT ──
    JWT_SECRET_KEY: str = "CHANGE_ME_GENERATE_A_RANDOM_64_CHAR_HEX"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRY_HOURS: int = 8

    # ── Ollama ──
    OLLAMA_HOST: str = "http://ollama:11434"
    OLLAMA_MODEL: str = "llama3.2"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"
    OLLAMA_VISION_MODEL: str = "moondream"
    OLLAMA_TEMPERATURE: float = 0.0
    OLLAMA_SEED: int = 42

    # ── App ──
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    SSL_KEYFILE: str = ""
    SSL_CERTFILE: str = ""
    LOG_LEVEL: str = "INFO"
    MAX_PDF_PAGES: int = 200
    PDF_PARSE_TIMEOUT_SECONDS: int = 30

    # ── Org Defaults ──
    MAX_OKF_BUNDLE_SIZE_GB: int = 2
    MAX_CONCURRENT_AGENT_TASKS: int = 3
    MAX_USERS_PER_ORG: int = 50
    AGENT_TIMEOUT_SECONDS: int = 120

    # ── Retrieval (Parallel Fusion) ──
    RETRIEVAL_TOP_K: int = 5
    OKF_VERIFIED_BOOST: float = 0.3
    OKF_HIGH_TRUST_BOOST: float = 0.1
    CHUNK_MAX_TOKENS: int = 512
    RETRIEVAL_SCORE_FLOOR: float = 0.5

    # ── Rate Limiting ──
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_WINDOW_MINUTES: int = 10

    # ── Environment & Security ──
    ENVIRONMENT: str = "development"
    CORS_ORIGINS_RAW: str = "http://localhost:8000,http://127.0.0.1:8000,http://localhost:5500,http://127.0.0.1:5500"
    MAX_UPLOAD_SIZE_MB: int = 50

    @property
    def CORS_ORIGINS(self) -> list:
        return [o.strip() for o in self.CORS_ORIGINS_RAW.split(",") if o.strip()]

    def validate_security(self) -> None:
        """
        Enforce cryptographic and credential hygiene before boot.
        Blocks deployment with placeholder or low-entropy secrets.
        """
        is_prod = self.ENVIRONMENT.lower() in ("production", "prod", "staging")
        placeholder_jwt = "CHANGE_ME_GENERATE_A_RANDOM_64_CHAR_HEX"
        placeholder_db = "CHANGE_ME_IN_PRODUCTION"

        if is_prod:
            if self.JWT_SECRET_KEY == placeholder_jwt or len(self.JWT_SECRET_KEY) < 32:
                raise ValueError(
                    "CRITICAL SECURITY FAILURE: Default or weak JWT_SECRET_KEY configured in production. "
                    "Generate a cryptographically secure key with: openssl rand -hex 32"
                )
            if self.POSTGRES_PASSWORD == placeholder_db or len(self.POSTGRES_PASSWORD) < 8:
                raise ValueError(
                    "CRITICAL SECURITY FAILURE: Default or weak POSTGRES_PASSWORD configured in production."
                )
        else:
            if len(self.JWT_SECRET_KEY) < 16:
                raise ValueError("JWT_SECRET_KEY must be at least 16 characters even in development.")
            # Fail-safe signal: warn if placeholder credentials survive into dev boot,
            # so they can never be silently promoted with ENVIRONMENT=production later.
            if self.JWT_SECRET_KEY == placeholder_jwt or self.POSTGRES_PASSWORD == placeholder_db:
                import logging
                logging.getLogger("certivane.security").warning(
                    "PLACEHOLDER CREDENTIALS detected in non-production config. "
                    "Set ENVIRONMENT=production intentionally — boot will fail with these values."
                )

    # ── Paths ──
    OKF_BASE_PATH: str = "/data/orgs"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
