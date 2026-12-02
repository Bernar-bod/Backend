from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import app
from app.models.usuario import Usuario

TEST_EMAIL = "pytest.auth@papercontrol.com"
TEST_PASSWORD = "Pytest123!"


def _delete_test_user() -> None:
    with SessionLocal() as db:
        db.execute(delete(Usuario).where(Usuario.email == TEST_EMAIL))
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
