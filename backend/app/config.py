from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values shipped in .env.example / README. Refusing to boot in production with any of
# these stops a copy-pasted example config from becoming a live credential.
_PLACEHOLDER_MARKERS = ("change-this", "changeme", "test-secret")
_MIN_JWT_SECRET_LENGTH = 32


class Settings(BaseSettings):
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle_seconds: int = 1800

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    card_encryption_key: str

    first_admin_name: str = "Admin"
    first_admin_email: str = "admin@example.com"
    first_admin_password: str = "change-this-password"
    upload_dir: str = "uploads"

    # Comma-separated exact origins allowed to call this API with credentials
    # (e.g. "https://orders.example.com"). Empty in development falls back to the
    # localhost/LAN regex in app/main.py; required in production. Never use "*" while
    # allow_credentials is True.
    allowed_origins: str = ""
    # Comma-separated Host headers accepted in production (e.g. "api.example.com").
    # Empty disables the check.
    allowed_hosts: str = ""
    # Interactive API docs expose the full schema; off by default in production.
    enable_docs: bool | None = None

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def docs_enabled(self) -> bool:
        return self.enable_docs if self.enable_docs is not None else not self.is_production

    @property
    def origin_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]

    @model_validator(mode="after")
    def _validate_production(self):
        if not self.is_production:
            return self
        problems: list[str] = []
        if len(self.jwt_secret_key) < _MIN_JWT_SECRET_LENGTH:
            problems.append(f"JWT_SECRET_KEY must be at least {_MIN_JWT_SECRET_LENGTH} characters")
        for name in ("jwt_secret_key", "card_encryption_key", "first_admin_password"):
            value = getattr(self, name).lower()
            if any(marker in value for marker in _PLACEHOLDER_MARKERS):
                problems.append(f"{name.upper()} still holds a placeholder value")
        if not self.origin_list:
            problems.append("ALLOWED_ORIGINS must list the exact frontend origin(s)")
        if "*" in self.origin_list:
            problems.append("ALLOWED_ORIGINS must not contain '*' (credentials are enabled)")
        if self.database_url.startswith("sqlite"):
            problems.append("DATABASE_URL must point at PostgreSQL, not SQLite")
        if problems:
            raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self


settings = Settings()
