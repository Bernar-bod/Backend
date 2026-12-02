from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables/.env."""

    # Default to local SQLite for Day 1 (no Docker/Postgres required).
    # PostgreSQL example: postgresql+psycopg://papercontrol:papercontrol@localhost:5432/papercontrol
    database_url: str = "sqlite:///./papercontrol.db"

    # Development default only. In production set JWT_SECRET via environment.
    jwt_secret: str = "dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "http://localhost:8081",
        "http://127.0.0.1:8081",
    ]

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
