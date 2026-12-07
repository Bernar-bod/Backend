"""Recuperación de contraseña por correo (código de un solo uso)."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.usuario import Usuario

logger = logging.getLogger(__name__)

CODIGO_MINUTOS = 30


def _normalizar_email(email: str) -> str:
    return email.strip().lower()


def _hash_codigo(codigo: str, email: str) -> str:
    base = f"{_normalizar_email(email)}:{codigo}:{settings.jwt_secret}".encode("utf-8")
    return hashlib.sha256(base).hexdigest()


def _generar_codigo() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _smtp_configurado() -> bool:
    return bool(settings.smtp_host and settings.smtp_user and settings.smtp_password and settings.smtp_from)


def _enviar_correo(destino: str, codigo: str, nombre: str) -> None:
    if not _smtp_configurado():
        raise RuntimeError("El correo SMTP no está configurado.")

    mensaje = EmailMessage()
    mensaje["Subject"] = "Código para recuperar tu contraseña - PaperControl"
    mensaje["From"] = settings.smtp_from
    mensaje["To"] = destino
    mensaje.set_content(
        f"Hola {nombre},\n\n"
        f"Recibimos una solicitud para restablecer tu contraseña de PaperControl.\n\n"
        f"Tu código de verificación es: {codigo}\n\n"
        f"Este código vence en {CODIGO_MINUTOS} minutos y solo se puede usar una vez.\n"
        "Si no solicitaste este cambio, puedes ignorar este correo.\n\n"
        "Equipo PaperControl"
    )

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(mensaje)


def solicitar_recuperacion(db: Session, email: str) -> None:
    """Genera y envía un código si el usuario existe. No revela existencia."""
    usuario = db.scalar(select(Usuario).where(Usuario.email == _normalizar_email(email)))
    if usuario is None or not usuario.activo:
        return

    codigo = _generar_codigo()
    usuario.reset_token_hash = _hash_codigo(codigo, usuario.email)
    usuario.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=CODIGO_MINUTOS
    )
    db.commit()

    try:
        _enviar_correo(usuario.email, codigo, usuario.nombre)
    except Exception:
        # No revelar detalles al cliente; el log ayuda en desarrollo.
        logger.exception("No se pudo enviar el correo de recuperación a %s", usuario.email)


def restablecer_contrasena(db: Session, *, email: str, codigo: str, nueva_contrasena: str) -> bool:
    """Valida el código y actualiza la contraseña. Devuelve False si no es válido."""
    usuario = db.scalar(select(Usuario).where(Usuario.email == _normalizar_email(email)))
    if usuario is None or not usuario.activo:
        return False
    if not usuario.reset_token_hash or not usuario.reset_token_expires_at:
        return False

    ahora = datetime.now(timezone.utc)
    expira = usuario.reset_token_expires_at
    if expira.tzinfo is None:
        expira = expira.replace(tzinfo=timezone.utc)
    if expira < ahora:
        usuario.reset_token_hash = None
        usuario.reset_token_expires_at = None
        db.commit()
        return False

    esperado = usuario.reset_token_hash
    recibido = _hash_codigo(codigo.strip(), usuario.email)
    if not hmac.compare_digest(esperado, recibido):
        return False

    usuario.password_hash = hash_password(nueva_contrasena)
    usuario.reset_token_hash = None
    usuario.reset_token_expires_at = None
    db.commit()
    return True
