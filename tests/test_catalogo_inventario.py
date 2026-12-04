from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import app
from app.models.movimiento_inventario import MovimientoInventario
from app.models.producto import Producto
from app.models.usuario import Usuario

PREFIX = "pytest.cat."
PASSWORD = "Pytest123!"
CODIGO_A = f"{PREFIX}A"
CODIGO_B = f"{PREFIX}B"

USERS = {
    "admin": ("Admin Catálogo", "administrador"),
    "vendedor": ("Vendedor Catálogo", "vendedor"),
    "cliente": ("Cliente Catálogo", "cliente"),
}


def _email(key: str) -> str:
    return f"{PREFIX}{key}@papercontrol.com"


def _cleanup() -> None:
    with SessionLocal() as db:
        user_ids = db.scalars(select(Usuario.id).where(Usuario.email.like(f"{PREFIX}%"))).all()
        producto_ids = db.scalars(
            select(Producto.id).where(Producto.codigo.like(f"{PREFIX}%"))
        ).all()
        if producto_ids:
            db.execute(
                delete(MovimientoInventario).where(
                    MovimientoInventario.producto_id.in_(producto_ids)
                )
            )
            db.execute(delete(Producto).where(Producto.id.in_(producto_ids)))
        if user_ids:
            db.execute(
                delete(MovimientoInventario).where(
                    MovimientoInventario.usuario_id.in_(user_ids)
                )
            )
            db.execute(delete(Usuario).where(Usuario.id.in_(user_ids)))
        db.commit()


def _crear_usuarios() -> None:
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


def setup_function() -> None:
    _cleanup()
    _crear_usuarios()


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
    codigo: str,
    *,
    stock: int = 10,
    stock_minimo: int = 2,
    categoria: str = "Pruebas",
) -> dict[str, object]:
    response = client.post(
        "/api/v1/productos",
        headers=headers,
        json={
            "codigo": codigo,
            "nombre": f"Producto {codigo}",
            "categoria": categoria,
            "precio": "1500.50",
            "stock": stock,
            "stock_minimo": stock_minimo,
            "proveedor": "Proveedor de prueba",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_admin_crea_producto_y_kardex_inicial() -> None:
    with TestClient(app) as client:
        headers = _login(client, "admin")
        creado = _crear_producto(client, headers, CODIGO_A, stock=10)

        assert creado["codigo"] == CODIGO_A
        assert Decimal(str(creado["precio"])) == Decimal("1500.50")
        assert creado["stock"] == 10
        assert creado["bajo_stock"] is False

        movimientos = client.get(
            f"/api/v1/productos/{creado['id']}/movimientos", headers=headers
        )
        assert movimientos.status_code == 200
        kardex = movimientos.json()
        assert len(kardex) == 1
        assert kardex[0]["tipo"] == "entrada"
        assert kardex[0]["stock_anterior"] == 0
        assert kardex[0]["stock_nuevo"] == 10
        assert kardex[0]["usuario_nombre"] == "Admin Catálogo"


def test_producto_sin_nombre_devuelve_422_con_el_campo() -> None:
    with TestClient(app) as client:
        headers = _login(client, "admin")
        response = client.post(
            "/api/v1/productos",
            headers=headers,
            json={
                "codigo": CODIGO_B,
                "categoria": "Pruebas",
                "precio": "1000.00",
            },
        )
        assert response.status_code == 422
        errores = response.json()["detail"]
        assert any("nombre" in str(error["loc"]) for error in errores)


def test_codigo_duplicado_devuelve_409() -> None:
    with TestClient(app) as client:
        headers = _login(client, "admin")
        _crear_producto(client, headers, CODIGO_A)
        response = client.post(
            "/api/v1/productos",
            headers=headers,
            json={
                "codigo": CODIGO_A.lower(),
                "nombre": "Otro producto",
                "categoria": "Pruebas",
                "precio": "1000.00",
            },
        )
        assert response.status_code == 409


def test_cliente_no_puede_crear_ni_ver_inventario() -> None:
    with TestClient(app) as client:
        headers = _login(client, "cliente")
        response = client.post(
            "/api/v1/productos",
            headers=headers,
            json={
                "codigo": CODIGO_A,
                "nombre": "Producto",
                "categoria": "Pruebas",
                "precio": "1000.00",
            },
        )
        assert response.status_code == 403
        assert client.get("/api/v1/inventario", headers=headers).status_code == 403


def test_catalogo_busca_por_texto_y_categoria() -> None:
    with TestClient(app) as client:
        headers = _login(client, "admin")
        _crear_producto(client, headers, CODIGO_A, categoria="Cuadernos")
        _crear_producto(client, headers, CODIGO_B, categoria="Escritura")

        cliente = _login(client, "cliente")
        por_texto = client.get(
            "/api/v1/productos", headers=cliente, params={"q": "pytest.cat.a"}
        )
        assert por_texto.status_code == 200
        codigos = {producto["codigo"] for producto in por_texto.json()}
        assert codigos == {CODIGO_A}

        por_categoria = client.get(
            "/api/v1/productos", headers=cliente, params={"categoria": "escritura"}
        )
        codigos_categoria = {p["codigo"] for p in por_categoria.json()}
        assert CODIGO_B in codigos_categoria
        assert CODIGO_A not in codigos_categoria

        categorias = client.get("/api/v1/productos/categorias", headers=cliente)
        assert "Cuadernos" in categorias.json()
        assert "Escritura" in categorias.json()


def test_entrada_salida_y_suma_del_kardex() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        vendedor = _login(client, "vendedor")
        producto = _crear_producto(client, admin, CODIGO_A, stock=10)
        url = f"/api/v1/productos/{producto['id']}/ajustes"

        entrada = client.post(
            url,
            headers=vendedor,
            json={"tipo": "entrada", "cantidad": 5, "motivo": "Compra a proveedor"},
        )
        assert entrada.status_code == 200, entrada.text
        assert entrada.json()["stock_anterior"] == 10
        assert entrada.json()["stock_nuevo"] == 15
        assert entrada.json()["usuario_nombre"] == "Vendedor Catálogo"

        salida = client.post(
            url,
            headers=vendedor,
            json={"tipo": "salida", "cantidad": 4, "motivo": "Venta en mostrador"},
        )
        assert salida.status_code == 200
        assert salida.json()["cantidad"] == -4
        assert salida.json()["stock_nuevo"] == 11

        kardex = client.get(
            f"/api/v1/productos/{producto['id']}/movimientos", headers=admin
        ).json()
        assert sum(movimiento["cantidad"] for movimiento in kardex) == 11
        detalle = client.get(
            f"/api/v1/productos/{producto['id']}", headers=admin
        ).json()
        assert detalle["stock"] == 11


def test_salida_mayor_al_stock_se_rechaza_sin_cambios() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        producto = _crear_producto(client, admin, CODIGO_A, stock=3)
        url = f"/api/v1/productos/{producto['id']}/ajustes"

        response = client.post(
            url, headers=admin, json={"tipo": "salida", "cantidad": 4}
        )
        assert response.status_code == 400
        assert "Stock insuficiente" in response.json()["detail"]

        detalle = client.get(
            f"/api/v1/productos/{producto['id']}", headers=admin
        ).json()
        assert detalle["stock"] == 3
        kardex = client.get(
            f"/api/v1/productos/{producto['id']}/movimientos", headers=admin
        ).json()
        assert len(kardex) == 1


def test_ajuste_fija_el_stock_y_alertas_de_minimo() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        producto = _crear_producto(
            client, admin, CODIGO_A, stock=10, stock_minimo=5
        )
        url = f"/api/v1/productos/{producto['id']}/ajustes"

        ajuste = client.post(
            url, headers=admin, json={"tipo": "ajuste", "cantidad": 2, "motivo": "Conteo físico"}
        )
        assert ajuste.status_code == 200
        assert ajuste.json()["cantidad"] == -8
        assert ajuste.json()["stock_nuevo"] == 2

        alertas = client.get("/api/v1/inventario/alertas", headers=admin)
        assert alertas.status_code == 200
        codigos = {item["codigo"] for item in alertas.json()}
        assert CODIGO_A in codigos

        resumen = client.get("/api/v1/inventario/resumen", headers=admin)
        assert resumen.status_code == 200
        assert resumen.json()["productos_bajo_stock"] >= 1
        assert Decimal(str(resumen.json()["valor_total"])) > 0


def test_baja_logica_oculta_del_catalogo_solo_al_cliente() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        cliente = _login(client, "cliente")
        producto = _crear_producto(client, admin, CODIGO_A)
        url = f"/api/v1/productos/{producto['id']}"

        baja = client.delete(url, headers=admin)
        assert baja.status_code == 204

        visibles = client.get(
            "/api/v1/productos", headers=cliente, params={"q": CODIGO_A}
        ).json()
        assert visibles == []
        assert client.get(url, headers=cliente).status_code == 404

        inactivos = client.get(
            "/api/v1/productos",
            headers=admin,
            params={"q": CODIGO_A, "incluir_inactivos": "true"},
        ).json()
        assert [p["codigo"] for p in inactivos] == [CODIGO_A]
        assert inactivos[0]["activo"] is False


def test_buscar_producto_por_codigo_de_barras() -> None:
    with TestClient(app) as client:
        headers = _login(client, "cliente")
        admin_headers = _login(client, "admin")
        creado = _crear_producto(client, admin_headers, CODIGO_A, stock=7)

        encontrado = client.get(
            f"/api/v1/productos/codigo/{CODIGO_A.lower()}", headers=headers
        )
        assert encontrado.status_code == 200, encontrado.text
        assert encontrado.json()["id"] == creado["id"]
        assert encontrado.json()["stock"] == 7

        inexistente = client.get(
            "/api/v1/productos/codigo/NO-EXISTE-999", headers=headers
        )
        assert inexistente.status_code == 404
