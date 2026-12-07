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

    # Notificaciones push (RF-19/RF-20/RF-21).
    # Se activan solo cuando existe un proyecto Firebase y su cuenta de servicio.
    # Sin credenciales, el servicio usa un notificador no-op que no falla.
    fcm_enabled: bool = False
    firebase_credentials_file: str | None = None
    # Cada cuántos minutos se revisan pedidos vencidos. 0 desactiva el bucle.
    recordatorios_intervalo_minutos: int = 0

    # Correo SMTP para recuperación de contraseña.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool = True

    # Datos del responsable del tratamiento que se publican en la política de
    # privacidad y en la página de eliminación de cuenta (requisito de Google
    # Play). En producción se sobrescriben por variables de entorno.
    negocio_nombre: str = "PaperControl"
    negocio_nit: str = ""
    privacidad_email: str = "privacidad@papercontrol.com"
    privacidad_telefono: str = ""
    privacidad_direccion: str = ""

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
