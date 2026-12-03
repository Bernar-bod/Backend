from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, or_, select

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import app
from app.models.detalle_pedido import DetallePedido
from app.models.movimiento_inventario import MovimientoInventario
from app.models.pago import Pago
from app.models.pedido import Pedido
from app.models.producto import Producto
from app.models.usuario import Usuario

PREFIX = "pytest.pdf."
PASSWORD = "Pytest123!"


def _email(key: str) -> str:
    return f"{PREFIX}{key}@papercontrol.com"


def _cleanup() -> None:
    with SessionLocal() as db:
        usuario_ids = list(
            db.scalars(
                select(Usuario.id).where(Usuario.email.like(f"{PREFIX}%"))
            ).all()
        )
        if not usuario_ids:
            return
        pedido_ids = list(
            db.scalars(
                select(Pedido.id).where(
                    or_(
                        Pedido.cliente_id.in_(usuario_ids),
                        Pedido.vendedor_id.in_(usuario_ids),
                    )
                )
            ).all()
        )
        if pedido_ids:
            db.execute(delete(Pago).where(Pago.pedido_id.in_(pedido_ids)))
            db.execute(
                delete(DetallePedido).where(
                    DetallePedido.pedido_id.in_(pedido_ids)
                )
            )
            db.execute(delete(Pedido).where(Pedido.id.in_(pedido_ids)))
        producto_ids = list(
            db.scalars(
                select(Producto.id).where(Producto.codigo.like("pytest.pdf.%"))
            ).all()
        )
        if producto_ids:
            db.execute(
                delete(MovimientoInventario).where(
                    MovimientoInventario.producto_id.in_(producto_ids)
                )
            )
            db.execute(
                delete(DetallePedido).where(
                    DetallePedido.producto_id.in_(producto_ids)
                )
            )
            db.execute(delete(Producto).where(Producto.id.in_(producto_ids)))
        db.execute(delete(Usuario).where(Usuario.id.in_(usuario_ids)))
        db.commit()


def setup_function() -> None:
    _cleanup()
    with SessionLocal() as db:
        for key, nombre, rol in (
            ("admin", "Admin PDF", "administrador"),
            ("vendedor", "Vendedor PDF", "vendedor"),
            ("cliente", "Cliente PDF", "cliente"),
            ("otro", "Otro Cliente PDF", "cliente"),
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


def _crear_pago(client: TestClient) -> tuple[dict[str, str], int, int]:
    admin = _login(client, "admin")
    vendedor = _login(client, "vendedor")
    cliente = _login(client, "cliente")

    producto = client.post(
        "/api/v1/productos",
        headers=admin,
        json={
            "codigo": f"pytest.pdf.{uuid4().hex[:10]}",
            "nombre": "Cuaderno comprobante",
            "categoria": "Cuadernos",
            "precio": "2500.00",
            "stock": 20,
            "stock_minimo": 1,
        },
    )
    assert producto.status_code == 201, producto.text

    pedido = client.post(
        "/api/v1/pedidos",
        headers=cliente,
        json={"items": [{"producto_id": producto.json()["id"], "cantidad": 2}]},
    )
    assert pedido.status_code == 201, pedido.text
    pedido_id = pedido.json()["id"]

    assert (
        client.post(f"/api/v1/pedidos/{pedido_id}/confirmar", headers=vendedor).status_code
        == 200
    )
    pago = client.post(
        f"/api/v1/pedidos/{pedido_id}/pagos",
        headers=vendedor,
        json={"monto": "2000.00", "metodo": "efectivo", "referencia": "Pytest PDF"},
    )
    assert pago.status_code == 200, pago.text
    pago_id = pago.json()["pagos"][-1]["id"]
    return cliente, pedido_id, int(pago_id)


def test_comprobante_pdf_para_personal_y_cliente_dueno() -> None:
    with TestClient(app) as client:
        cliente, pedido_id, pago_id = _crear_pago(client)
        admin = _login(client, "admin")

        propio = client.get(f"/api/v1/pagos/{pago_id}/comprobante", headers=cliente)
        assert propio.status_code == 200, propio.text
        assert propio.headers["content-type"] == "application/pdf"
        assert propio.content.startswith(b"%PDF")
        assert len(propio.content) > 1000
        assert f"comprobante-{pago_id}.pdf" in propio.headers["content-disposition"]

        personal = client.get(f"/api/v1/pagos/{pago_id}/comprobante", headers=admin)
        assert personal.status_code == 200
        assert personal.content.startswith(b"%PDF")

        detalle = client.get(f"/api/v1/pedidos/{pedido_id}", headers=cliente).json()
        assert detalle["pagos"][0]["id"] == pago_id


def test_comprobante_rechaza_a_otro_cliente_y_pago_inexistente() -> None:
    with TestClient(app) as client:
        _, _, pago_id = _crear_pago(client)
        otro = _login(client, "otro")

        ajeno = client.get(f"/api/v1/pagos/{pago_id}/comprobante", headers=otro)
        assert ajeno.status_code == 403

        inexistente = client.get(
            "/api/v1/pagos/99999999/comprobante", headers=otro
        )
        assert inexistente.status_code == 404

        sin_sesion = client.get(f"/api/v1/pagos/{pago_id}/comprobante")
        assert sin_sesion.status_code == 401


def test_comprobante_sin_pagos_requiere_sesion() -> None:
    with TestClient(app) as client:
        # El endpoint de cierre de caja sigue exigiendo rol del personal.
        respuesta = client.get("/api/v1/pagos/cierre")
        assert respuesta.status_code == 401
