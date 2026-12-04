from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import app
from app.models.pedido import Pedido
from app.models.usuario import Usuario

PASSWORD = "Pytest123!"
_created_user_ids: list[int] = []


def _crear_usuario(email: str) -> int:
    with SessionLocal() as db:
        usuario = Usuario(
            nombre="Cuenta de Prueba",
            email=email,
            password_hash=hash_password(PASSWORD),
            rol="cliente",
            telefono="0999999999",
            fcm_token="token-de-prueba",
            activo=True,
        )
        db.add(usuario)
        db.commit()
        db.refresh(usuario)
        _created_user_ids.append(usuario.id)
        return usuario.id


def _crear_pedido_pendiente(cliente_id: int) -> int:
    with SessionLocal() as db:
        pedido = Pedido(cliente_id=cliente_id, estado="pendiente", total=0)
        db.add(pedido)
        db.commit()
        db.refresh(pedido)
        return pedido.id


def _limpiar() -> None:
    if not _created_user_ids:
        return
    with SessionLocal() as db:
        pedidos = list(
            db.scalars(
                select(Pedido.id).where(
                    Pedido.cliente_id.in_(_created_user_ids)
                )
            ).all()
        )
        if pedidos:
            db.execute(delete(Pedido).where(Pedido.id.in_(pedidos)))
        db.execute(delete(Usuario).where(Usuario.id.in_(_created_user_ids)))
        db.commit()
    _created_user_ids.clear()


def teardown_function() -> None:
    _limpiar()


def _login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def test_paginas_legales_publicas() -> None:
    with TestClient(app) as client:
        privacidad = client.get("/privacidad")
        eliminacion = client.get("/eliminar-cuenta")

    assert privacidad.status_code == 200
    assert "text/html" in privacidad.headers["content-type"]
    assert "Política de Privacidad" in privacidad.text
    assert settings.privacidad_email in privacidad.text
    assert "/eliminar-cuenta" in privacidad.text

    assert eliminacion.status_code == 200
    assert "Eliminar mi cuenta" in eliminacion.text
    assert settings.privacidad_email in eliminacion.text


def test_eliminar_cuenta_anonimiza_y_cancela_pedidos_pendientes() -> None:
    email = "pytest.cuenta.eliminar@papercontrol.com"
    usuario_id = _crear_usuario(email)
    pedido_id = _crear_pedido_pendiente(usuario_id)

    with TestClient(app) as client:
        token = _login(client, email)
        headers = {"Authorization": f"Bearer {token}"}

        incorrecta = client.post(
            "/api/v1/auth/me/eliminar",
            json={"password": "contraseña-incorrecta"},
            headers=headers,
        )
        assert incorrecta.status_code == 400
        assert "contraseña" in incorrecta.json()["detail"].lower()

        eliminada = client.post(
            "/api/v1/auth/me/eliminar",
            json={"password": PASSWORD},
            headers=headers,
        )
        assert eliminada.status_code == 204

        # El token anterior deja de ser válido y ya no se puede iniciar sesión.
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": PASSWORD},
            ).status_code
            == 401
        )

    with SessionLocal() as db:
        usuario = db.get(Usuario, usuario_id)
        pedido = db.get(Pedido, pedido_id)
        assert usuario is not None
        assert usuario.activo is False
        assert usuario.nombre == "Cuenta eliminada"
        assert usuario.email.startswith(f"eliminado+{usuario_id}@")
        assert usuario.telefono is None
        assert usuario.fcm_token is None
        assert pedido is not None
        assert pedido.estado == "cancelado"
