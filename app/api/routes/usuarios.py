from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.usuario import Usuario
from app.schemas.auth import UserOut

router = APIRouter(prefix="/usuarios", tags=["Usuarios"])


def _to_user_out(user: Usuario) -> UserOut:
    return UserOut(
        id=user.id,
        nombre=user.nombre,
        full_name=user.nombre,
        email=user.email,
        rol=user.rol,
    )


@router.get("", response_model=list[UserOut])
def listar_usuarios(
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    """Lista las cuentas registradas. Función exclusiva del administrador (CA-02)."""
    usuarios = db.scalars(select(Usuario).order_by(Usuario.id)).all()
    return [_to_user_out(user) for user in usuarios]
