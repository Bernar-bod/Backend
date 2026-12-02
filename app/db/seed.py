"""Crea los usuarios de demostración de PaperControl.

Uso:
    .venv\\Scripts\\python.exe -m app.db.seed
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.usuario import Usuario

DEMO_USERS: list[dict[str, str]] = [
    {
        "nombre": "Ana Torres",
        "email": "admin@papercontrol.com",
        "password": "Admin123!",
        "rol": "administrador",
    },
    {
        "nombre": "Carlos Pérez",
        "email": "vendedor@papercontrol.com",
        "password": "Vendedor123!",
        "rol": "vendedor",
    },
    {
        "nombre": "María López",
        "email": "cliente@papercontrol.com",
        "password": "Cliente123!",
        "rol": "cliente",
    },
]


def seed_users(db: Session) -> int:
    """Inserta los usuarios que falten. Devuelve cuántos se crearon."""
    created = 0
    for data in DEMO_USERS:
        exists = db.scalar(select(Usuario).where(Usuario.email == data["email"]))
        if exists is not None:
            print(f"Ya existe: {data['email']} ({data['rol']})")
            continue

        db.add(
            Usuario(
                nombre=data["nombre"],
                email=data["email"],
                password_hash=hash_password(data["password"]),
                rol=data["rol"],
                activo=True,
            )
        )
        created += 1
        print(f"Creado: {data['email']} ({data['rol']})")
    return created


def main() -> None:
    with SessionLocal() as db:
        created = seed_users(db)
        db.commit()
    print(f"Usuarios nuevos: {created}")


if __name__ == "__main__":
    main()
