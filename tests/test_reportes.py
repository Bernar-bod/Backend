from decimal import Decimal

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

PREFIX = "pytest.rep."
PASSWORD = "Pytest123!"
PREFIJO_CODIGO = "pytest.rep."
PRECIO = Decimal("1000.00")

USERS = {
    "admin": ("Admin Reportes", "administrador"),
    "vendedor": ("Vendedor Reportes", "vendedor"),
    "cliente": ("Cliente Reportes", "cliente"),
}


def _email(key: str) -> str:
    return f"{PREFIX}{key}@papercontrol.com"


def _cleanup() -> None:
    with SessionLocal() as db:
        user_ids = db.scalars(
            select(Usuario.id).where(Usuario.email.like(f"{PREFIX}%"))
        ).all()
        producto_ids = db.scalars(
            select(Producto.id).where(Producto.codigo.like(f"{PREFIJO_CODIGO}%"))
        ).all()
        pedido_ids = (
            db.scalars(
                select(Pedido.id).where(
                    or_(
                        Pedido.cliente_id.in_(user_ids),
                        Pedido.vendedor_id.in_(user_ids),
                    )
                )
            ).all()
            if user_ids
            else []
        )
        if pedido_ids:
            db.execute(delete(Pago).where(Pago.pedido_id.in_(pedido_ids)))
            db.execute(
                delete(DetallePedido).where(DetallePedido.pedido_id.in_(pedido_ids))
            )
            db.execute(delete(Pedido).where(Pedido.id.in_(pedido_ids)))
        if producto_ids:
            db.execute(
                delete(MovimientoInventario).where(
                    MovimientoInventario.producto_id.in_(producto_ids)
                )
            )
        if user_ids:
            db.execute(
                delete(MovimientoInventario).where(
                    MovimientoInventario.usuario_id.in_(user_ids)
                )
            )
            db.execute(delete(Usuario).where(Usuario.id.in_(user_ids)))
        if producto_ids:
            db.execute(delete(Producto).where(Producto.id.in_(producto_ids)))
        db.commit()


def setup_function() -> None:
    _cleanup()
    with SessionLocal() as db:
        for key, (nombre, rol) in USERS.items():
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


def _producto(
    client: TestClient, headers: dict[str, str], codigo: str, nombre: str
) -> dict:
    response = client.post(
        "/api/v1/productos",
        headers=headers,
        json={
            "codigo": codigo,
            "nombre": nombre,
            "categoria": "Reportes",
            "precio": str(PRECIO),
            "stock": 50,
            "stock_minimo": 1,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _pedido(
    client: TestClient, headers: dict[str, str], producto_id: int, cantidad: int
) -> dict:
    response = client.post(
        "/api/v1/pedidos",
        headers=headers,
        json={"items": [{"producto_id": producto_id, "cantidad": cantidad}]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _confirmar_entregar(
    client: TestClient, headers: dict[str, str], pedido_id: int
) -> None:
    assert (
        client.post(f"/api/v1/pedidos/{pedido_id}/confirmar", headers=headers).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/pedidos/{pedido_id}/estado",
            headers=headers,
            json={"estado": "preparado"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/pedidos/{pedido_id}/estado",
            headers=headers,
            json={"estado": "entregado"},
        ).status_code
        == 200
    )


def test_ventas_resume_pagos_y_serie() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente")

        base = client.get("/api/v1/reportes/ventas?dias=7", headers=admin).json()
        base_hoy = Decimal(str(base["hoy"]))
        base_total = Decimal(str(base["total_periodo"]))
        base_dia = Decimal(str(base["serie"][-1]["total"]))
        base_pagos = int(base["serie"][-1]["pagos"])

        producto = _producto(client, admin, "pytest.rep.A", "Cuaderno reportes")
        pedido = _pedido(client, cliente, int(producto["id"]), 2)
        _confirmar_entregar(client, vendedor, int(pedido["id"]))
        pago = client.post(
            f"/api/v1/pedidos/{pedido['id']}/pagos",
            headers=vendedor,
            json={"monto": "1000.00", "metodo": "efectivo"},
        )
        assert pago.status_code == 200, pago.text

        response = client.get("/api/v1/reportes/ventas?dias=7", headers=admin)
        assert response.status_code == 200, response.text
        datos = response.json()
        assert Decimal(str(datos["hoy"])) == base_hoy + Decimal("1000.00")
        assert Decimal(str(datos["total_periodo"])) == base_total + Decimal("1000.00")
        assert len(datos["serie"]) == 7
        assert Decimal(str(datos["serie"][-1]["total"])) == base_dia + Decimal("1000.00")
        assert datos["serie"][-1]["pagos"] == base_pagos + 1


def test_productos_mas_vendidos_y_baja_rotacion() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente")
        vendido = _producto(client, admin, "pytest.rep.VEND", "Producto vendido")
        quieto = _producto(client, admin, "pytest.rep.QUIET", "Producto quieto")

        pedido = _pedido(client, cliente, int(vendido["id"]), 3)
        _confirmar_entregar(client, vendedor, int(pedido["id"]))

        response = client.get("/api/v1/reportes/productos?limite=50", headers=admin)
        assert response.status_code == 200, response.text
        datos = response.json()
        vendido_dato = next(
            item
            for item in datos["mas_vendidos"]
            if item["codigo"] == "pytest.rep.VEND"
        )
        assert vendido_dato["cantidad"] == 3
        codigos_baja = [item["codigo"] for item in datos["baja_rotacion"]]
        assert "pytest.rep.QUIET" in codigos_baja
        quieto_dato = next(
            item
            for item in datos["baja_rotacion"]
            if item["codigo"] == "pytest.rep.QUIET"
        )
        assert quieto_dato["cantidad"] == 0


def test_cuentas_por_cobrar_suma_saldos() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente")
        base = client.get(
            "/api/v1/reportes/cuentas-por-cobrar", headers=admin
        ).json()
        base_total = Decimal(str(base["total"]))
        base_cantidad = int(base["cantidad"])

        producto = _producto(client, admin, "pytest.rep.CXC", "Producto cartera")

        primero = _pedido(client, cliente, int(producto["id"]), 2)  # 2000
        client.post(
            f"/api/v1/pedidos/{primero['id']}/pagos",
            headers=vendedor,
            json={"monto": "500.00", "metodo": "efectivo"},
        )
        _pedido(client, cliente, int(producto["id"]), 1)  # 1000 sin abonos

        response = client.get("/api/v1/reportes/cuentas-por-cobrar", headers=admin)
        assert response.status_code == 200, response.text
        datos = response.json()
        assert datos["cantidad"] == base_cantidad + 2
        assert Decimal(str(datos["total"])) == base_total + Decimal("2500.00")
        assert all(Decimal(str(pedido["saldo"])) > 0 for pedido in datos["pedidos"])


def test_reportes_solo_para_administrador() -> None:
    with TestClient(app) as client:
        vendedor = _login(client, "vendedor")
        for ruta in ("/ventas", "/productos", "/cuentas-por-cobrar"):
            response = client.get(f"/api/v1/reportes{ruta}", headers=vendedor)
            assert response.status_code == 403
