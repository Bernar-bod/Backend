from typing import Literal

from pydantic import BaseModel, Field, field_validator

RolUsuario = Literal["administrador", "vendedor", "cliente"]


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class ResetPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    codigo: str = Field(min_length=6, max_length=6)
    nueva_contrasena: str = Field(min_length=8, max_length=72)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("codigo")
    @classmethod
    def normalize_codigo(cls, value: str) -> str:
        codigo = value.strip()
        if not codigo.isdigit() or len(codigo) != 6:
            raise ValueError("El código debe tener 6 dígitos.")
        return codigo


class RegisterRequest(BaseModel):
    nombre: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=72)
    telefono: str | None = Field(default=None, max_length=30)

    @field_validator("nombre")
    @classmethod
    def normalize_nombre(cls, value: str) -> str:
        nombre = " ".join(value.split())
        if len(nombre) < 2:
            raise ValueError("Ingresa tu nombre completo.")
        return nombre

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        usuario, separador, dominio = email.partition("@")
        if not separador or not usuario or "." not in dominio:
            raise ValueError("Ingresa un correo electrónico válido.")
        return email

    @field_validator("telefono")
    @classmethod
    def normalize_telefono(cls, value: str | None) -> str | None:
        if value is None:
            return None
        telefono = value.strip()
        return telefono or None


class DeleteAccountRequest(BaseModel):
    """Confirmación con contraseña para eliminar la propia cuenta."""

    password: str = Field(min_length=1, max_length=128)


class FcmTokenIn(BaseModel):
    """Token de Firebase Cloud Messaging del dispositivo."""

    token: str = Field(min_length=1, max_length=255)

    @field_validator("token")
    @classmethod
    def normalize_token(cls, value: str) -> str:
        token = value.strip()
        if not token:
            raise ValueError("El token de notificaciones no puede estar vacío.")
        return token


class UsuarioCreate(BaseModel):
    """Cuenta creada por un administrador (RF-02)."""

    nombre: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=72)
    rol: RolUsuario
    telefono: str | None = Field(default=None, max_length=30)

    @field_validator("nombre")
    @classmethod
    def normalize_nombre(cls, value: str) -> str:
        nombre = " ".join(value.split())
        if len(nombre) < 2:
            raise ValueError("Ingresa el nombre completo.")
        return nombre

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        usuario, separador, dominio = email.partition("@")
        if not separador or not usuario or "." not in dominio:
            raise ValueError("Ingresa un correo electrónico válido.")
        return email

    @field_validator("telefono")
    @classmethod
    def normalize_telefono(cls, value: str | None) -> str | None:
        return (value or "").strip() or None


class UsuarioUpdate(BaseModel):
    """Cambios de perfil, rol o estado de una cuenta (RF-02)."""

    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    telefono: str | None = Field(default=None, max_length=30)
    rol: RolUsuario | None = None
    activo: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=72)

    @field_validator("nombre")
    @classmethod
    def normalize_nombre(cls, value: str | None) -> str | None:
        if value is None:
            return None
        nombre = " ".join(value.split())
        if len(nombre) < 2:
            raise ValueError("Ingresa el nombre completo.")
        return nombre

    @field_validator("telefono")
    @classmethod
    def normalize_telefono(cls, value: str | None) -> str | None:
        return (value or "").strip() or None


class UserOut(BaseModel):
    id: int
    nombre: str
    full_name: str
    email: str
    rol: str
    telefono: str | None = None
    activo: bool = True
    tiene_push: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
