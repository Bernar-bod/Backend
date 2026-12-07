from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.core.security import hash_password, verify_password
from app.main import app
from app.models.usuario import Usuario
from app.services import password_reset_service

TEST_EMAIL = "pytest.auth@papercontrol.com"
TEST_PASSWORD = "Pytest123!"
REGISTER_EMAIL = "pytest.register@papercontrol.com"


def _delete_test_user() -> None:
    with SessionLocal() as db:
        db.execute(
            delete(Usuario).where(
                Usuario.email.in_([TEST_EMAIL, REGISTER_EMAIL])
            )
        )
        db.commit()


def setup_function() -> None:
    _delete_test_user()
    with SessionLocal() as db:
        db.add(
            Usuario(
                nombre="Usuario de Prueba",
                email=TEST_EMAIL,
                password_hash=hash_password(TEST_PASSWORD),
                rol="cliente",
                activo=True,
            )
        )
        db.commit()


def teardown_function() -> None:
    _delete_test_user()


def test_login_ok_and_me() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["access_token"]
        assert body["token_type"] == "bearer"
        assert body["user"]["email"] == TEST_EMAIL
        assert body["user"]["rol"] == "cliente"

        me = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
        assert me.status_code == 200
        assert me.json()["email"] == TEST_EMAIL


def test_login_with_wrong_password_returns_401() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={"email": TEST_EMAIL, "password": "contraseña-incorrecta"},
        )
    assert response.status_code == 401


def test_me_requires_token() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_register_creates_client_session() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "nombre": "  Cliente   Nuevo  ",
                "email": "  Pytest.Register@PaperControl.com ",
                "password": "Registro123!",
                "telefono": " 0999999999 ",
            },
        )
        assert response.status_code == 201
        body = response.json()
        assert body["access_token"]
        assert body["user"]["email"] == REGISTER_EMAIL
        assert body["user"]["nombre"] == "Cliente Nuevo"
        assert body["user"]["rol"] == "cliente"

        me = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
        assert me.status_code == 200
        assert me.json()["email"] == REGISTER_EMAIL

        login = client.post(
            "/api/v1/auth/login",
            json={"email": REGISTER_EMAIL, "password": "Registro123!"},
        )
        assert login.status_code == 200

    with SessionLocal() as db:
        user = db.scalar(select(Usuario).where(Usuario.email == REGISTER_EMAIL))
        assert user is not None
        assert user.telefono == "0999999999"


def test_register_duplicate_email_returns_409() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "nombre": "Duplicado",
                "email": TEST_EMAIL,
                "password": "Registro123!",
            },
        )
    assert response.status_code == 409
    assert "Ya existe" in response.json()["detail"]


def test_register_rejects_short_password() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "nombre": "Cliente Corto",
                "email": REGISTER_EMAIL,
                "password": "corta",
            },
        )
    assert response.status_code == 422


def test_register_ignores_requested_role() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "nombre": "Cliente con Rol",
                "email": REGISTER_EMAIL,
                "password": "Registro123!",
                "rol": "administrador",
            },
        )
    assert response.status_code == 201
    assert response.json()["user"]["rol"] == "cliente"


def test_register_rejects_blank_name() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "nombre": "   ",
                "email": REGISTER_EMAIL,
                "password": "Registro123!",
            },
        )
    assert response.status_code == 422


def test_forgot_password_envia_codigo_y_permite_reset(monkeypatch) -> None:
    codigo = "123456"
    enviados: dict[str, str] = {}

    monkeypatch.setattr(password_reset_service, "_generar_codigo", lambda: codigo)
    monkeypatch.setattr(
        password_reset_service,
        "_enviar_correo",
        lambda destino, cod, nombre: enviados.update(
            {"destino": destino, "codigo": cod, "nombre": nombre}
        ),
    )

    with TestClient(app) as client:
        forgot = client.post("/api/v1/auth/forgot-password", json={"email": TEST_EMAIL})
        assert forgot.status_code == 200
        assert "correo" in forgot.json()["message"].lower()

        reset = client.post(
            "/api/v1/auth/reset-password",
            json={
                "email": TEST_EMAIL,
                "codigo": codigo,
                "nueva_contrasena": "NuevaClave123!",
            },
        )
        assert reset.status_code == 200

        login = client.post(
            "/api/v1/auth/login",
            json={"email": TEST_EMAIL, "password": "NuevaClave123!"},
        )
        assert login.status_code == 200

    assert enviados["destino"] == TEST_EMAIL
    assert enviados["codigo"] == codigo

    with SessionLocal() as db:
        user = db.scalar(select(Usuario).where(Usuario.email == TEST_EMAIL))
        assert user is not None
        assert user.reset_token_hash is None
        assert user.reset_token_expires_at is None
        assert verify_password("NuevaClave123!", user.password_hash)


def test_forgot_password_no_revela_si_correo_no_existe(monkeypatch) -> None:
    llamado = {"envio": False}
    monkeypatch.setattr(
        password_reset_service,
        "_enviar_correo",
        lambda *args, **kwargs: llamado.__setitem__("envio", True),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "no-existe@papercontrol.com"},
        )
    assert response.status_code == 200
    assert llamado["envio"] is False


def test_reset_password_rechaza_codigo_invalido(monkeypatch) -> None:
    monkeypatch.setattr(password_reset_service, "_generar_codigo", lambda: "111111")
    monkeypatch.setattr(password_reset_service, "_enviar_correo", lambda *a, **k: None)

    with TestClient(app) as client:
        client.post("/api/v1/auth/forgot-password", json={"email": TEST_EMAIL})
        response = client.post(
            "/api/v1/auth/reset-password",
            json={
                "email": TEST_EMAIL,
                "codigo": "999999",
                "nueva_contrasena": "NuevaClave123!",
            },
        )
    assert response.status_code == 400
