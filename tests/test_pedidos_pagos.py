from datetime import date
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

PREFIX = "pytest.ped."
PASSWORD = "Pytest123!"
CODIGO = f"{PREFIX}PROD-001"
PRECIO = Decimal("2500.00")

USERS = {
    "admin": ("Admin Pedidos", "administrador"),
    "vendedor": ("Vendedor Pedidos", "vendedor"),
    "cliente_a": ("Cliente Pedidos A", "cliente"),
    "cliente_b": ("Cliente Pedidos B", "cliente"),
}


def _email(key: str) -> str:
    return f"{PREFIX}{key}@papercontrol.com"


def _cleanup() -> None:
    with SessionLocal() as db:
        user_ids = db.scalars(select(Usuario.id).where(Usuario.email.like(f"{PREFIX}%"))).all()
        producto_ids = db.scalars(
            select(Producto.id).where(Producto.codigo.like(f"{PREFIX}%"))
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
            db.execute(delete(DetallePedido).where(DetallePedido.pedido_id.in_(pedido_ids)))
            db.execute(delete(Pedido).where(Pedido.id.in_(pedido_ids)))
        if user_ids:
            db.execute(delete(Pago).where(Pago.usuario_id.in_(user_ids)))
            db.execute(
                delete(MovimientoInventario).where(
                    MovimientoInventario.usuario_id.in_(user_ids)
                )
            )
        if producto_ids:
            db.execute(
                delete(MovimientoInventario).where(
                    MovimientoInventario.producto_id.in_(producto_ids)
                )
            )
            db.execute(delete(Producto).where(Producto.id.in_(producto_ids)))
        if user_ids:
            db.execute(delete(Usuario).where(Usuario.id.in_(user_ids)))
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


def _crear_producto(
    client: TestClient,
    headers: dict[str, str],
    *,
    stock: int = 10,
) -> dict[str, object]:
    response = client.post(
        "/api/v1/productos",
        headers=headers,
        json={
            "codigo": CODIGO,
            "nombre": "Producto de pedidos",
            "categoria": "Pruebas",
            "precio": str(PRECIO),
            "stock": stock,
            "stock_minimo": 1,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _crear_pedido(
    client: TestClient,
    headers: dict[str, str],
    producto_id: int,
    cantidad: int = 2,
) -> dict[str, object]:
    response = client.post(
        "/api/v1/pedidos",
        headers=headers,
        json={"items": [{"producto_id": producto_id, "cantidad": cantidad}]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _stock(client: TestClient, headers: dict[str, str], producto_id: int) -> int:
    response = client.get(f"/api/v1/productos/{producto_id}", headers=headers)
    assert response.status_code == 200, response.text
    return int(response.json()["stock"])


def _confirmar(
    client: TestClient,
    headers: dict[str, str],
    pedido_id: int,
) -> dict[str, object]:
    response = client.post(f"/api/v1/pedidos/{pedido_id}/confirmar", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_cliente_crea_pedido_pendiente_sin_tocar_stock() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        cliente = _login(client, "cliente_a")
        producto = _crear_producto(client, admin, stock=10)

        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=2)

        assert pedido["estado"] == "pendiente"
        assert Decimal(str(pedido["total"])) == PRECIO * 2
        assert Decimal(str(pedido["saldo"])) == PRECIO * 2
        assert Decimal(str(pedido["total_pagado"])) == Decimal("0.00")
        assert pedido["cliente_id"] == _id_de(client, cliente)
        assert pedido["items"] == 1
        assert pedido["detalles"][0]["cantidad"] == 2
        assert _stock(client, admin, int(producto["id"])) == 10

        kardex = client.get(
            f"/api/v1/productos/{producto['id']}/movimientos", headers=admin
        ).json()
        assert len(kardex) == 1  # solo el stock inicial


def _id_de(client: TestClient, headers: dict[str, str]) -> int:
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 200, response.text
    return int(response.json()["id"])


def test_pedido_sin_stock_o_con_producto_repetido_se_rechaza() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        cliente = _login(client, "cliente_a")
        producto = _crear_producto(client, admin, stock=3)

        sin_stock = client.post(
            "/api/v1/pedidos",
            headers=cliente,
            json={"items": [{"producto_id": producto["id"], "cantidad": 4}]},
        )
        assert sin_stock.status_code == 400
        assert "Stock insuficiente" in sin_stock.json()["detail"]

        repetido = client.post(
            "/api/v1/pedidos",
            headers=cliente,
            json={
                "items": [
                    {"producto_id": producto["id"], "cantidad": 1},
                    {"producto_id": producto["id"], "cantidad": 1},
                ]
            },
        )
        assert repetido.status_code == 400


def test_cliente_no_puede_crear_pedido_para_otro() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        cliente = _login(client, "cliente_a")
        otro = _id_de(client, _login(client, "cliente_b"))
        producto = _crear_producto(client, admin, stock=10)

        response = client.post(
            "/api/v1/pedidos",
            headers=cliente,
            json={
                "cliente_id": otro,
                "items": [{"producto_id": producto["id"], "cantidad": 1}],
            },
        )
        assert response.status_code == 403


def test_confirmar_descuenta_stock_y_registra_kardex() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente_a")
        producto = _crear_producto(client, admin, stock=10)
        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=3)

        confirmado = _confirmar(client, vendedor, int(pedido["id"]))

        assert confirmado["estado"] == "confirmado"
        assert confirmado["vendedor_nombre"] == "Vendedor Pedidos"
        assert _stock(client, admin, int(producto["id"])) == 7

        kardex = client.get(
            f"/api/v1/productos/{producto['id']}/movimientos", headers=admin
        ).json()
        salida = [movimiento for movimiento in kardex if movimiento["tipo"] == "salida"]
        assert len(salida) == 1
        assert salida[0]["cantidad"] == -3
        assert salida[0]["stock_anterior"] == 10
        assert salida[0]["stock_nuevo"] == 7
        assert "Pedido" in salida[0]["motivo"]
        assert sum(item["cantidad"] for item in kardex) == 7

        segunda = client.post(
            f"/api/v1/pedidos/{pedido['id']}/confirmar", headers=vendedor
        )
        assert segunda.status_code == 400


def test_confirmar_sin_stock_no_cambia_nada() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente_a")
        producto = _crear_producto(client, admin, stock=10)
        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=3)

        ajuste = client.post(
            f"/api/v1/productos/{producto['id']}/ajustes",
            headers=admin,
            json={"tipo": "ajuste", "cantidad": 1, "motivo": "Conteo"},
        )
        assert ajuste.status_code == 200

        response = client.post(
            f"/api/v1/pedidos/{pedido['id']}/confirmar", headers=vendedor
        )
        assert response.status_code == 400
        assert "Stock insuficiente" in response.json()["detail"]

        assert _stock(client, admin, int(producto["id"])) == 1
        detalle = client.get(f"/api/v1/pedidos/{pedido['id']}", headers=vendedor).json()
        assert detalle["estado"] == "pendiente"


def test_transiciones_y_pedido_entregado_no_se_cancela() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente_a")
        producto = _crear_producto(client, admin, stock=10)
        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=1)
        url = f"/api/v1/pedidos/{pedido['id']}/estado"

        salto = client.post(url, headers=vendedor, json={"estado": "entregado"})
        assert salto.status_code == 400

        _confirmar(client, vendedor, int(pedido["id"]))
        preparado = client.post(url, headers=vendedor, json={"estado": "preparado"})
        assert preparado.status_code == 200
        assert preparado.json()["estado"] == "preparado"

        entregado = client.post(url, headers=vendedor, json={"estado": "entregado"})
        assert entregado.status_code == 200
        assert entregado.json()["estado"] == "entregado"

        cancelar = client.post(url, headers=vendedor, json={"estado": "cancelado"})
        assert cancelar.status_code == 400
        assert "entregado" in cancelar.json()["detail"].lower()


def test_cancelar_pedido_confirmado_repone_stock() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente_a")
        producto = _crear_producto(client, admin, stock=10)
        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=2)

        _confirmar(client, vendedor, int(pedido["id"]))
        assert _stock(client, admin, int(producto["id"])) == 8

        cancelado = client.post(
            f"/api/v1/pedidos/{pedido['id']}/estado",
            headers=vendedor,
            json={"estado": "cancelado"},
        )
        assert cancelado.status_code == 200
        assert cancelado.json()["estado"] == "cancelado"
        assert _stock(client, admin, int(producto["id"])) == 10

        kardex = client.get(
            f"/api/v1/productos/{producto['id']}/movimientos", headers=admin
        ).json()
        assert any(
            movimiento["tipo"] == "entrada" and "Cancelación" in (movimiento["motivo"] or "")
            for movimiento in kardex
        )


def test_abonos_reducen_saldo_y_rechazan_exceso() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente_a")
        producto = _crear_producto(client, admin, stock=10)
        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=2)
        _confirmar(client, vendedor, int(pedido["id"]))
        url = f"/api/v1/pedidos/{pedido['id']}/pagos"

        primero = client.post(
            url,
            headers=vendedor,
            json={"monto": "2000.00", "metodo": "efectivo"},
        )
        assert primero.status_code == 200, primero.text
        assert Decimal(str(primero.json()["total_pagado"])) == Decimal("2000.00")
        assert Decimal(str(primero.json()["saldo"])) == Decimal("3000.00")
        assert len(primero.json()["pagos"]) == 1

        exceso = client.post(
            url,
            headers=vendedor,
            json={"monto": "4000.00", "metodo": "transferencia"},
        )
        assert exceso.status_code == 400
        assert "supera el saldo" in exceso.json()["detail"]

        segundo = client.post(
            url,
            headers=vendedor,
            json={
                "monto": "3000.00",
                "metodo": "transferencia",
                "referencia": "TRF-123",
            },
        )
        assert segundo.status_code == 200
        assert Decimal(str(segundo.json()["saldo"])) == Decimal("0.00")
        assert Decimal(str(segundo.json()["total_pagado"])) == Decimal("5000.00")
        assert len(segundo.json()["pagos"]) == 2

        pagado = client.post(
            url, headers=vendedor, json={"monto": "100.00", "metodo": "efectivo"}
        )
        assert pagado.status_code == 400

        con_saldo = client.get(
            "/api/v1/pedidos", headers=vendedor, params={"con_saldo": "true"}
        ).json()
        assert all(Decimal(str(pedido["saldo"])) > 0 for pedido in con_saldo)
        assert str(pedido["id"]) not in {str(item["id"]) for item in con_saldo}


def test_permisos_de_pedidos_y_pagos_por_cliente() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente_a")
        otro = _login(client, "cliente_b")
        producto = _crear_producto(client, admin, stock=10)
        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=1)
        _confirmar(client, vendedor, int(pedido["id"]))
        url = f"/api/v1/pedidos/{pedido['id']}"

        propio = client.get(url, headers=cliente)
        assert propio.status_code == 200
        assert propio.json()["cliente_nombre"] == "Cliente Pedidos A"

        ajeno = client.get(url, headers=otro)
        assert ajeno.status_code == 403

        pago = client.post(
            f"{url}/pagos",
            headers=cliente,
            json={"monto": "100.00", "metodo": "efectivo"},
        )
        assert pago.status_code == 403

        todos = client.get("/api/v1/pedidos", headers=vendedor)
        assert todos.status_code == 200
        assert any(item["id"] == pedido["id"] for item in todos.json())


def test_cierre_de_caja_cuadra_con_los_pagos_del_dia() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente_a")
        producto = _crear_producto(client, admin, stock=10)
        hoy = date.today().isoformat()

        antes = client.get("/api/v1/pagos/cierre", headers=vendedor, params={"fecha": hoy})
        assert antes.status_code == 200
        antes_json = antes.json()

        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=2)
        _confirmar(client, vendedor, int(pedido["id"]))
        pago_url = f"/api/v1/pedidos/{pedido['id']}/pagos"
        client.post(pago_url, headers=vendedor, json={"monto": "2000.00", "metodo": "efectivo"})
        client.post(
            pago_url,
            headers=vendedor,
            json={"monto": "3000.00", "metodo": "transferencia", "referencia": "TRF-CIERRE"},
        )

        despues = client.get("/api/v1/pagos/cierre", headers=vendedor, params={"fecha": hoy})
        assert despues.status_code == 200
        despues_json = despues.json()

        assert Decimal(str(despues_json["total"])) - Decimal(str(antes_json["total"])) == Decimal(
            "5000.00"
        )
        assert despues_json["cantidad_pagos"] - antes_json["cantidad_pagos"] == 2
        assert Decimal(
            str(despues_json["por_metodo"].get("efectivo", "0"))
        ) - Decimal(str(antes_json["por_metodo"].get("efectivo", "0"))) == Decimal("2000.00")
        assert Decimal(
            str(despues_json["por_metodo"].get("transferencia", "0"))
        ) - Decimal(
            str(antes_json["por_metodo"].get("transferencia", "0"))
        ) == Decimal("3000.00")

        cliente_intenta = client.get(
            "/api/v1/pagos/cierre", headers=cliente, params={"fecha": hoy}
        )
        assert cliente_intenta.status_code == 403
