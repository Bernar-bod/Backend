from datetime import date, timedelta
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
from app.services import notificaciones

PREFIX = "pytest.notif."
PASSWORD = "Pytest123!"
CODIGO = "pytest.notif.PROD"
PRECIO = Decimal("1000.00")

USERS = {
    "admin": ("Admin Notificaciones", "administrador"),
    "vendedor": ("Vendedor Notificaciones", "vendedor"),
    "cliente": ("Cliente Notificaciones", "cliente"),
}


class Capturador(notificaciones.Notificador):
    """Notificador de prueba que guarda cada envío en memoria."""

    nombre = "capturador"

    def __init__(self) -> None:
        self.envios: list[tuple[list[str], notificaciones.Mensaje]] = []

    def enviar(self, tokens: list[str], mensaje: notificaciones.Mensaje) -> int:
        self.envios.append((list(tokens), mensaje))
        return len(tokens)


def _email(key: str) -> str:
    return f"{PREFIX}{key}@papercontrol.com"


def _cleanup() -> None:
    with SessionLocal() as db:
        user_ids = db.scalars(
            select(Usuario.id).where(Usuario.email.like(f"{PREFIX}%"))
        ).all()
        producto_ids = db.scalars(
            select(Producto.id).where(Producto.codigo == CODIGO)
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
    notificaciones.reset_notificador()


def _login(client: TestClient, key: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": _email(key), "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _crear_producto(
    client: TestClient, headers: dict[str, str], *, stock: int = 10, minimo: int = 2
) -> dict:
    response = client.post(
        "/api/v1/productos",
        headers=headers,
        json={
            "codigo": CODIGO,
            "nombre": "Producto de notificaciones",
            "categoria": "Pruebas",
            "precio": str(PRECIO),
            "stock": stock,
            "stock_minimo": minimo,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _crear_pedido(
    client: TestClient, headers: dict[str, str], producto_id: int, cantidad: int = 2
) -> dict:
    response = client.post(
        "/api/v1/pedidos",
        headers=headers,
        json={"items": [{"producto_id": producto_id, "cantidad": cantidad}]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _registrar_token(client: TestClient, headers: dict[str, str], token: str) -> None:
    response = client.put(
        "/api/v1/usuarios/me/fcm-token", headers=headers, json={"token": token}
    )
    assert response.status_code == 204, response.text


def test_token_push_se_guarda_y_se_limpia() -> None:
    with TestClient(app) as client:
        headers = _login(client, "cliente")
        _registrar_token(client, headers, "token-de-prueba-123")

        with SessionLocal() as db:
            usuario = db.scalar(select(Usuario).where(Usuario.email == _email("cliente")))
            assert usuario is not None
            assert usuario.fcm_token == "token-de-prueba-123"

        response = client.delete("/api/v1/usuarios/me/fcm-token", headers=headers)
        assert response.status_code == 204

        with SessionLocal() as db:
            usuario = db.scalar(select(Usuario).where(Usuario.email == _email("cliente")))
            assert usuario is not None
            assert usuario.fcm_token is None


def test_confirmar_y_pagar_notifican_al_cliente() -> None:
    capturador = Capturador()
    notificaciones._notificador = capturador

    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente")
        _registrar_token(client, cliente, "token-cliente")
        _registrar_token(client, admin, "token-admin")

        producto = _crear_producto(client, admin, stock=5, minimo=3)
        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=2)

        confirmado = client.post(
            f"/api/v1/pedidos/{pedido['id']}/confirmar", headers=vendedor
        )
        assert confirmado.status_code == 200, confirmado.text

        tipos = [mensaje.datos["tipo"] for _, mensaje in capturador.envios]
        assert "estado_pedido" in tipos
        estado = next(
            mensaje
            for _, mensaje in capturador.envios
            if mensaje.datos["tipo"] == "estado_pedido"
        )
        assert estado.datos["estado"] == "confirmado"
        assert "pendiente" not in estado.cuerpo.lower()

        # El stock bajó de 5 a 3 (mínimo 3): se avisa al administrador.
        stock = next(
            mensaje
            for _, mensaje in capturador.envios
            if mensaje.datos["tipo"] == "stock_minimo"
        )
        assert "stock mínimo" in stock.titulo.lower()

        antes = len(capturador.envios)
        pago = client.post(
            f"/api/v1/pedidos/{pedido['id']}/pagos",
            headers=vendedor,
            json={"monto": "500.00", "metodo": "efectivo"},
        )
        assert pago.status_code == 200, pago.text
        assert len(capturador.envios) == antes + 1
        tipo_pago = capturador.envios[-1][1]
        assert tipo_pago.datos["tipo"] == "pago"
        assert tipo_pago.datos["saldo"] == "1500.00"

        preparado = client.post(
            f"/api/v1/pedidos/{pedido['id']}/estado",
            headers=vendedor,
            json={"estado": "preparado"},
        )
        assert preparado.status_code == 200, preparado.text
        assert capturador.envios[-1][1].datos["estado"] == "preparado"


def test_recordatorios_solo_para_saldos_vencidos() -> None:
    capturador = Capturador()
    notificaciones._notificador = capturador

    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        cliente = _login(client, "cliente")
        _registrar_token(client, cliente, "token-cliente")

        producto = _crear_producto(client, admin, stock=20, minimo=1)
        vencido = date.today() - timedelta(days=1)

        # Pedido con saldo y fecha vencida.
        pedido = _crear_pedido(client, cliente, int(producto["id"]), cantidad=2)
        response = client.patch(
            f"/api/v1/pedidos/{pedido['id']}/vencimiento",
            headers=vendedor,
            json={"fecha_vencimiento": vencido.isoformat()},
        )
        assert response.status_code == 200, response.text
        assert response.json()["fecha_vencimiento"] == vencido.isoformat()

        primero = client.post("/api/v1/pedidos/recordatorios", headers=admin)
        assert primero.status_code == 200, primero.text
        assert primero.json()["recordatorios_enviados"] == 1
        assert capturador.envios[-1][1].datos["tipo"] == "recordatorio_saldo"

        # No se repite el recordatorio en la siguiente ejecución.
        segundo = client.post("/api/v1/pedidos/recordatorios", headers=admin)
        assert segundo.json()["recordatorios_enviados"] == 0

        # Pedido pagado por completo y vencido: no genera recordatorio.
        pagado = _crear_pedido(client, cliente, int(producto["id"]), cantidad=1)
        client.patch(
            f"/api/v1/pedidos/{pagado['id']}/vencimiento",
            headers=vendedor,
            json={"fecha_vencimiento": vencido.isoformat()},
        )
        completo = client.post(
            f"/api/v1/pedidos/{pagado['id']}/pagos",
            headers=vendedor,
            json={"monto": str(PRECIO), "metodo": "transferencia"},
        )
        assert completo.status_code == 200, completo.text

        tercero = client.post("/api/v1/pedidos/recordatorios", headers=admin)
        assert tercero.json()["recordatorios_enviados"] == 0


def test_recordatorios_requiere_administrador() -> None:
    with TestClient(app) as client:
        vendedor = _login(client, "vendedor")
        response = client.post("/api/v1/pedidos/recordatorios", headers=vendedor)
        assert response.status_code == 403
