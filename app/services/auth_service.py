from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.models.usuario import Usuario


def authenticate(db: Session, email: str, password: str) -> Usuario | None:
    """Valida credenciales y devuelve el usuario activo o None."""
    normalized_email = email.strip().lower()
    user = db.scalar(select(Usuario).where(Usuario.email == normalized_email))
    if user is None or not user.activo:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user
