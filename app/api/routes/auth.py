from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import create_access_token
from app.models.usuario import Usuario
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserOut
from app.services.auth_service import authenticate, register_cliente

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


@router.get("/me", response_model=UserOut)
def me(current_user: Usuario = Depends(get_current_user)) -> UserOut:
    """Devuelve el perfil del usuario autenticado."""
    return _to_user_out(current_user)
