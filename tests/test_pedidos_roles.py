from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import app
from app.models.detalle_pedido import DetallePedido
from app.models.pedido import Pedido
from app.models.producto import Producto
from app.models.usuario import Usuario

PREFIX = "pytest.roles."
PASSWORD = "Pytest123!"

USERS = {
    "admin": ("Administrador de Prueba", "administrador"),
    "vendedor": ("Vendedor de Prueba", "vendedor"),
    "cliente_a": ("Cliente A", "cliente"),
    "cliente_b": ("Cliente B", "cliente"),
}


def _email(key: str) -> str:
    return f"{PREFIX}{key}@papercontrol.com"


def _cleanup() -> None:
    with SessionLocal() as db:
        user_ids = db.scalars(
            select(Usuario.id).where(Usuario.email.like(f"{PREFIX}%"))
        ).all()
        if user_ids:
            pedido_ids = db.scalars(
                select(Pedido.id).where(Pedido.cliente_id.in_(user_ids))
            ).all()
            if pedido_ids:
                db.execute(
                    delete(DetallePedido).where(
                        DetallePedido.pedido_id.in_(pedido_ids)
                    )
                )
                db.execute(delete(Pedido).where(Pedido.id.in_(pedido_ids)))
            db.execute(delete(Usuario).where(Usuario.id.in_(user_ids)))
        db.execute(delete(Producto).where(Producto.codigo.like(f"{PREFIX}%")))
        db.commit()


def setup_function() -> None:
    _cleanup()
    with SessionLocal() as db:
        created: dict[str, Usuario] = {}
        for key, (nombre, rol) in USERS.items():
            user = Usuario(
                nombre=nombre,
                email=_email(key),
                password_hash=hash_password(PASSWORD),
                rol=rol,
                activo=True,
            )
            db.add(user)
            created[key] = user
        db.flush()

        producto = Producto(
            codigo=f"{PREFIX}PYT-001",
            nombre="Producto de prueba",
            categoria="Pruebas",
            precio=Decimal("2500.00"),
            stock=10,
            stock_minimo=1,
        )
        db.add(producto)
        db.flush()

        for key, cantidad in (("cliente_a", 1), ("cliente_b", 2)):
            total = producto.precio * cantidad
            pedido = Pedido(
                cliente_id=created[key].id,
                vendedor_id=created["vendedor"].id,
                estado="pendiente",
                total=total,
            )
            db.add(pedido)
            db.flush()
            db.add(
                DetallePedido(
                    pedido_id=pedido.id,
                    producto_id=producto.id,
                    cantidad=cantidad,
                    precio_unitario=producto.precio,
                    subtotal=total,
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
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_cliente_solo_ve_sus_pedidos() -> None:
    with TestClient(app) as client:
        headers = _login(client, "cliente_a")
        response = client.get("/api/v1/pedidos/mios", headers=headers)

    assert response.status_code == 200
    pedidos = response.json()
    assert len(pedidos) == 1
    assert pedidos[0]["cliente_nombre"] is None
    assert pedidos[0]["estado"] == "pendiente"
    assert pedidos[0]["items"] == 1
    assert Decimal(pedidos[0]["total"]) == Decimal("2500.00")


def test_cliente_no_puede_listar_todos_los_pedidos() -> None:
    with TestClient(app) as client:
        headers = _login(client, "cliente_a")
        response = client.get("/api/v1/pedidos", headers=headers)

    assert response.status_code == 403


def test_vendedor_puede_listar_todos_los_pedidos() -> None:
    with TestClient(app) as client:
        headers = _login(client, "vendedor")
        response = client.get("/api/v1/pedidos", headers=headers)

    assert response.status_code == 200
    pedidos = response.json()
    assert len(pedidos) >= 2
    nombres = {pedido["cliente_nombre"] for pedido in pedidos}
    assert "Cliente A" in nombres
    assert "Cliente B" in nombres
    assert all(pedido["cliente_nombre"] for pedido in pedidos)


def test_cliente_no_puede_listar_usuarios() -> None:
    with TestClient(app) as client:
        headers = _login(client, "cliente_a")
        response = client.get("/api/v1/usuarios", headers=headers)

    assert response.status_code == 403


def test_vendedor_solo_ve_clientes_para_crear_pedidos() -> None:
    with TestClient(app) as client:
        headers = _login(client, "vendedor")
        response = client.get("/api/v1/usuarios", headers=headers)

    assert response.status_code == 200
    datos = response.json()
    assert datos
    assert all(usuario["rol"] == "cliente" for usuario in datos)
    emails = {usuario["email"] for usuario in datos}
    assert _email("cliente_a") in emails
    assert _email("admin") not in emails
    assert _email("vendedor") not in emails


def test_admin_puede_listar_usuarios() -> None:
    with TestClient(app) as client:
        headers = _login(client, "admin")
        response = client.get("/api/v1/usuarios", headers=headers)

    assert response.status_code == 200
    emails = {usuario["email"] for usuario in response.json()}
    assert _email("admin") in emails
    assert _email("cliente_a") in emails


def test_pedidos_mios_sin_token_devuelve_401() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/pedidos/mios")

    assert response.status_code == 401
