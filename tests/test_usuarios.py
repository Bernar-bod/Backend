from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import app
from app.models.usuario import Usuario

PREFIX = "pytest.usu."
PASSWORD = "Pytest123!"
NUEVO_EMAIL = f"{PREFIX}nuevo@papercontrol.com"


def _email(key: str) -> str:
    return f"{PREFIX}{key}@papercontrol.com"


def _cleanup() -> None:
    with SessionLocal() as db:
        db.execute(delete(Usuario).where(Usuario.email.like(f"{PREFIX}%")))
        db.commit()


def setup_function() -> None:
    _cleanup()
    with SessionLocal() as db:
        for key, nombre, rol in (
            ("admin", "Admin Usuarios", "administrador"),
            ("vendedor", "Vendedor Usuarios", "vendedor"),
            ("cliente", "Cliente Usuarios", "cliente"),
        ):
            db.add(
                Usuario(
                    nombre=nombre,
                    email=_email(key),
                    password_hash=hash_password(PASSWORD),
                    rol=rol,
                    activo=True,
                )
            )
        db.commit()


def teardown_function() -> None:
    _cleanup()


def _login(client: TestClient, key: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": _email(key), "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_crea_usuario_y_no_permite_duplicados() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        respuesta = client.post(
            "/api/v1/usuarios",
            headers=admin,
            json={
                "nombre": "  Nuevo   Vendedor ",
                "email": " Pytest.Usu.Nuevo@PaperControl.com ",
                "password": "Nuevo123!",
                "rol": "vendedor",
                "telefono": " 3001234567 ",
            },
        )
        assert respuesta.status_code == 201, respuesta.text
        datos = respuesta.json()
        assert datos["email"] == NUEVO_EMAIL
        assert datos["nombre"] == "Nuevo Vendedor"
        assert datos["rol"] == "vendedor"
        assert datos["telefono"] == "3001234567"
        assert datos["activo"] is True

        repetido = client.post(
            "/api/v1/usuarios",
            headers=admin,
            json={
                "nombre": "Otro",
                "email": NUEVO_EMAIL,
                "password": "Nuevo123!",
                "rol": "cliente",
            },
        )
        assert repetido.status_code == 409

        login = client.post(
            "/api/v1/auth/login",
            json={"email": NUEVO_EMAIL, "password": "Nuevo123!"},
        )
        assert login.status_code == 200


def test_vendedor_solo_lista_clientes_y_no_crea_usuarios() -> None:
    with TestClient(app) as client:
        vendedor = _login(client, "vendedor")
        listado = client.get("/api/v1/usuarios", headers=vendedor)
        assert listado.status_code == 200
        assert {usuario["rol"] for usuario in listado.json()} == {"cliente"}

        intento = client.post(
            "/api/v1/usuarios",
            headers=vendedor,
            json={
                "nombre": "No permitido",
                "email": NUEVO_EMAIL,
                "password": "Nuevo123!",
                "rol": "vendedor",
            },
        )
        assert intento.status_code == 403


def test_admin_cambia_rol_y_desactiva_cuenta() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        creado = client.post(
            "/api/v1/usuarios",
            headers=admin,
            json={
                "nombre": "Cambio de Rol",
                "email": NUEVO_EMAIL,
                "password": "Nuevo123!",
                "rol": "cliente",
            },
        ).json()

        cambio = client.patch(
            f"/api/v1/usuarios/{creado['id']}",
            headers=admin,
            json={"rol": "vendedor", "activo": False},
        )
        assert cambio.status_code == 200, cambio.text
        assert cambio.json()["rol"] == "vendedor"
        assert cambio.json()["activo"] is False

        bloqueado = client.post(
            "/api/v1/auth/login",
            json={"email": NUEVO_EMAIL, "password": "Nuevo123!"},
        )
        assert bloqueado.status_code == 401


def test_admin_no_puede_quitarse_su_propio_rol() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        yo = client.get("/api/v1/auth/me", headers=admin).json()
        respuesta = client.patch(
            f"/api/v1/usuarios/{yo['id']}",
            headers=admin,
            json={"rol": "cliente"},
        )
        assert respuesta.status_code == 400
        assert "propio rol" in respuesta.json()["detail"]

        desactivar = client.patch(
            f"/api/v1/usuarios/{yo['id']}",
            headers=admin,
            json={"activo": False},
        )
        assert desactivar.status_code == 400


def test_listado_por_rol_para_admin() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        response = client.get("/api/v1/usuarios?rol=vendedor", headers=admin)
        assert response.status_code == 200
        assert all(user["rol"] == "vendedor" for user in response.json())

        invalido = client.get("/api/v1/usuarios?rol=superadmin", headers=admin)
        assert invalido.status_code == 400
