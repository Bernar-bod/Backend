from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.security import hash_password
from app.models.usuario import Usuario
from app.schemas.auth import (
    FcmTokenIn,
    UserOut,
    UsuarioCreate,
    UsuarioUpdate,
)

router = APIRouter(prefix="/usuarios", tags=["Usuarios"])

ROLES = {"administrador", "vendedor", "cliente"}


def _to_user_out(user: Usuario) -> UserOut:
    return UserOut(
        id=user.id,
        nombre=user.nombre,
        full_name=user.nombre,
        email=user.email,
        rol=user.rol,
        telefono=user.telefono,
        activo=user.activo,
        tiene_push=bool(user.fcm_token),
    )


@router.get("", response_model=list[UserOut])
def listar_usuarios(
    rol: str | None = None,
    current_user: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    """Lista cuentas. El vendedor solo puede consultar clientes (RF-02)."""
    stmt = select(Usuario).order_by(Usuario.id)
    if current_user.rol == "vendedor":
        stmt = stmt.where(Usuario.rol == "cliente", Usuario.activo.is_(True))
        if rol is not None and rol != "cliente":
            return []
    elif rol is not None:
        if rol not in ROLES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Rol no válido.",
            )
        stmt = stmt.where(Usuario.rol == rol)

    return [_to_user_out(user) for user in db.scalars(stmt).all()]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def crear_usuario(
    payload: UsuarioCreate,
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Crea una cuenta con el rol indicado (RF-02)."""
    existente = db.scalar(
        select(Usuario.id).where(Usuario.email == payload.email)
    )
    if existente is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una cuenta con ese correo electrónico.",
        )

    usuario = Usuario(
        nombre=payload.nombre,
        email=payload.email,
        password_hash=hash_password(payload.password),
        rol=payload.rol,
        telefono=payload.telefono,
        activo=True,
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una cuenta con ese correo electrónico.",
        ) from None
    db.refresh(usuario)
    return _to_user_out(usuario)


@router.patch("/{usuario_id}", response_model=UserOut)
def actualizar_usuario(
    usuario_id: int,
    payload: UsuarioUpdate,
    current_user: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> UserOut:
    """Actualiza perfil, rol, estado o contraseña de una cuenta (RF-02)."""
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuario no encontrado.",
        )

    if usuario.id == current_user.id and (
        (payload.rol is not None and payload.rol != usuario.rol)
        or payload.activo is False
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No puedes cambiar tu propio rol ni desactivar tu cuenta.",
        )

    if payload.nombre is not None:
        usuario.nombre = payload.nombre
    if payload.telefono is not None:
        usuario.telefono = payload.telefono
    if payload.rol is not None:
        usuario.rol = payload.rol
    if payload.activo is not None:
        usuario.activo = payload.activo
    if payload.password is not None:
        usuario.password_hash = hash_password(payload.password)

    db.commit()
    db.refresh(usuario)
    return _to_user_out(usuario)


@router.put("/me/fcm-token", status_code=status.HTTP_204_NO_CONTENT)
def registrar_fcm_token(
    payload: FcmTokenIn,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Guarda el token push del dispositivo actual (RF-19)."""
    current_user.fcm_token = payload.token
    db.commit()


@router.delete("/me/fcm-token", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_fcm_token(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Olvida el token push, por ejemplo al cerrar sesión en el teléfono."""
    current_user.fcm_token = None
    db.commit()
