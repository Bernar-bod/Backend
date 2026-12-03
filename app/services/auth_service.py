from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.usuario import Usuario


def register_cliente(
    db: Session,
    *,
    nombre: str,
    email: str,
    password: str,
    telefono: str | None,
) -> Usuario | None:
    """Crea una cuenta de cliente. Devuelve None si el correo ya existe."""
    normalized_email = email.strip().lower()
    existente = db.scalar(select(Usuario.id).where(Usuario.email == normalized_email))
    if existente is not None:
        return None

    user = Usuario(
        nombre=nombre,
        email=normalized_email,
        password_hash=hash_password(password),
        rol="cliente",
        telefono=telefono,
        activo=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Otra solicitud registró el mismo correo al mismo tiempo.
        db.rollback()
        return None
    db.refresh(user)
    return user


def authenticate(db: Session, email: str, password: str) -> Usuario | None:
    """Valida credenciales y devuelve el usuario activo o None."""
    normalized_email = email.strip().lower()
    user = db.scalar(select(Usuario).where(Usuario.email == normalized_email))
    if user is None or not user.activo:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user
