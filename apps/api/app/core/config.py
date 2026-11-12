from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Kept for local development only.  It is rejected outside development/testing.
INSECURE_SECRET_DEFAULT = "dev-insecure-secret-key-change-in-production-1234567890"
INSECURE_AUDIT_HMAC_DEFAULT = "dev-insecure-audit-hmac-key-change-in-production-123456"

DEV_FALLBACK_DATABASE_URL = "sqlite:///./sellerresolve.db"


class Settings(BaseSettings):
    ENV: str = "development"
    DEBUG: bool = True
    SECRET_KEY: str = INSECURE_SECRET_DEFAULT
    AUDIT_HMAC_KEY: str | None = None

    # Database URL is required in production; falls back to SQLite in development/test.
    DATABASE_URL: str | None = None

    # Connection pool (ignored for SQLite, which uses StaticPool for :memory:).
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_ECHO: bool = False
    DB_USE_NULL_POOL: bool = False

    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ]

    SESSION_EXPIRY_SECONDS: int = 60 * 60 * 24 * 7  # 7 days
    SESSION_IDLE_SECONDS: int = 60 * 60 * 24  # 24 hours

    MAX_UPLOAD_BYTES: int = 5 * 1024 * 1024  # 5 MB
    UPLOAD_DIR: str = "./uploads"

    DEMO_MODE: bool = False
    SEED_DEMO: bool = False
    DEMO_PACING_SCALE: float = 1.0
    DEMO_LIVE_FALLBACK: bool = False
    DEMO_PASSWORD: str | None = None

    GEMINI_API_KEY: str | None = None
    LLM_PROVIDER: str = "fake"
    LLM_MODEL: str = "gemini-3.1-flash-lite-preview"

    SMTP_HOST: str | None = None
    SMTP_PORT: int | None = None
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None

    PROACTIVE_MONITOR_INTERVAL_MINUTES: int = 60

    # Session Lifetimes
    SESSION_ABSOLUTE_LIFETIME_SECONDS: int = 7 * 24 * 3600  # 7 days
    SESSION_IDLE_TIMEOUT_SECONDS: int = 24 * 3600  # 24 hours

    # Rate Limiting
    RATE_LIMIT_STORAGE_URI: str = "memory://"
    RATE_LIMIT_DEFAULT: str = "120/minute"
    RATE_LIMIT_LOGIN_IP: str = "5/minute"
    RATE_LIMIT_REGISTER_IP: str = "5/hour"
    RATE_LIMIT_INVITE: str = "20/minute"
    RATE_LIMIT_ORDER_LINK: str = "5/minute"
    RATE_LIMIT_CHAT_MESSAGE: str = "20/minute"
    RATE_LIMIT_FILE_UPLOAD: str = "10/minute"

    FORWARDED_ALLOW_IPS: str = "127.0.0.1,::1"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_security_settings(self) -> "Settings":
        env = (self.ENV or "development").lower()
        is_prod = env in {"production", "prod", "staging"}

        forbidden_pwd = "bunty" + "kishunty"
        if self.DATABASE_URL and forbidden_pwd in self.DATABASE_URL:
            raise ValueError(f"DATABASE_URL must not contain default password '{forbidden_pwd}'.")

        if self.DEMO_PACING_SCALE < 0:
            raise ValueError("DEMO_PACING_SCALE must be non-negative.")

        provider = (self.LLM_PROVIDER or "fake").strip().lower()
        if provider not in {"gemini", "fake", "scripted"}:
            raise ValueError("LLM_PROVIDER must be 'gemini', 'fake', or 'scripted'.")
        self.LLM_PROVIDER = provider

        if is_prod:
            if not self.DATABASE_URL:
                raise ValueError("DATABASE_URL must be explicitly configured outside development/testing.")

            if self.SECRET_KEY == INSECURE_SECRET_DEFAULT or len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "SECRET_KEY must be explicitly configured with at least 32 characters "
                    "outside development/testing. Refusing to start with the development default."
                )

            if (
                not self.AUDIT_HMAC_KEY
                or self.AUDIT_HMAC_KEY == INSECURE_AUDIT_HMAC_DEFAULT
                or len(self.AUDIT_HMAC_KEY) < 32
            ):
                raise ValueError(
                    "AUDIT_HMAC_KEY must be explicitly configured with at least 32 characters "
                    "outside development/testing."
                )

            if self.DEMO_MODE or self.SEED_DEMO or self.DEMO_LIVE_FALLBACK or provider == "scripted":
                raise ValueError("DEMO_MODE, SEED_DEMO, and LLM_PROVIDER='scripted' must not be enabled in production.")
        else:
            if provider == "scripted" and not self.DEMO_MODE:
                raise ValueError("LLM_PROVIDER='scripted' requires DEMO_MODE=true.")
            if not self.DATABASE_URL:
                self.DATABASE_URL = DEV_FALLBACK_DATABASE_URL
            if not self.AUDIT_HMAC_KEY:
                self.AUDIT_HMAC_KEY = INSECURE_AUDIT_HMAC_DEFAULT

        return self


settings = Settings()
