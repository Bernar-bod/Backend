from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import create_access_token, verify_password
from app.models.usuario import Usuario
from app.schemas.auth import (
    DeleteAccountRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserOut,
)
from app.services.auth_service import authenticate, delete_account, register_cliente
from app.services.password_reset_service import (
    restablecer_contrasena,
    solicitar_recuperacion,
)

router = APIRouter(prefix="/auth", tags=["Autenticación"])


def _to_user_out(user: Usuario) -> UserOut:
    return UserOut(
        id=user.id,
        nombre=user.nombre,
        full_name=user.nombre,
        email=user.email,
        rol=user.rol,
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Registra una cuenta de cliente y devuelve la sesión iniciada (RF-01)."""
    user = register_cliente(
        db,
        nombre=payload.nombre,
        email=payload.email,
        password=payload.password,
        telefono=payload.telefono,
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una cuenta con ese correo electrónico.",
        )

    token = create_access_token(str(user.id), user.rol)
    return TokenResponse(access_token=token, user=_to_user_out(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Autentica con correo y contraseña y devuelve un JWT."""
    user = authenticate(db, payload.email, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(str(user.id), user.rol)
    return TokenResponse(access_token=token, user=_to_user_out(user))


@router.post("/forgot-password", status_code=status.HTTP_200_OK)
def forgot_password(
    payload: ForgotPasswordRequest, db: Session = Depends(get_db)
) -> dict[str, str]:
    """Envía un código de recuperación si el correo existe (sin revelar existencia)."""
    solicitar_recuperacion(db, payload.email)
    return {
        "message": "Si el correo está registrado, enviaremos un código de recuperación."
    }


@router.post("/reset-password", status_code=status.HTTP_200_OK)
def reset_password(
    payload: ResetPasswordRequest, db: Session = Depends(get_db)
) -> dict[str, str]:
    """Restablece la contraseña con un código válido."""
    ok = restablecer_contrasena(
        db,
        email=payload.email,
        codigo=payload.codigo,
        nueva_contrasena=payload.nueva_contrasena,
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El código es inválido, expiró o el correo no es válido.",
        )
    return {"message": "Contraseña actualizada. Ya puedes iniciar sesión."}


@router.get("/me", response_model=UserOut)
def me(current_user: Usuario = Depends(get_current_user)) -> UserOut:
    """Devuelve el perfil del usuario autenticado."""
    return _to_user_out(current_user)


@router.post("/me/eliminar", status_code=status.HTTP_204_NO_CONTENT)
def eliminar_mi_cuenta(
    payload: DeleteAccountRequest,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Elimina la propia cuenta tras confirmar la contraseña (Google Play)."""
    if not verify_password(payload.password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contraseña no coincide.",
        )

    if current_user.rol == "administrador":
        otros_admins = db.scalar(
            select(func.count())
            .select_from(Usuario)
            .where(
                Usuario.rol == "administrador",
                Usuario.activo.is_(True),
                Usuario.id != current_user.id,
            )
        )
        if not otros_admins:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "No puedes eliminar la única cuenta de administrador. "
                    "Crea o activa otra antes de continuar."
                ),
            )

    delete_account(db, current_user)
