import base64
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import app
from app.models.movimiento_inventario import MovimientoInventario
from app.models.producto import Producto
from app.models.usuario import Usuario

PREFIX = "pytest.foto."
PASSWORD = "Pytest123!"
CODIGO = f"{PREFIX}PROD-001"

_FOTOS_DIR = Path(__file__).resolve().parents[1] / "app" / "static" / "uploads" / "productos"

# PNG 1x1 transparente, suficiente para validar el flujo de subida.
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

USERS = {
    "admin": ("Admin Foto", "administrador"),
    "vendedor": ("Vendedor Foto", "vendedor"),
}


def _email(key: str) -> str:
    return f"{PREFIX}{key}@papercontrol.com"


def _producto_ids() -> list[int]:
    with SessionLocal() as db:
        return list(
            db.scalars(select(Producto.id).where(Producto.codigo.like(f"{PREFIX}%"))).all()
        )


def _cleanup() -> None:
    producto_ids = _producto_ids()
    for producto_id in producto_ids:
        for ruta in _FOTOS_DIR.glob(f"{producto_id}-*"):
            ruta.unlink(missing_ok=True)

    with SessionLocal() as db:
        user_ids = db.scalars(select(Usuario.id).where(Usuario.email.like(f"{PREFIX}%"))).all()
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


def _crear_producto(client: TestClient, headers: dict[str, str]) -> dict[str, object]:
    response = client.post(
        "/api/v1/productos",
        headers=headers,
        json={
            "codigo": CODIGO,
            "nombre": "Producto con foto",
            "categoria": "Pruebas",
            "precio": "12000.00",
            "stock": 1,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_admin_sube_foto_y_se_sirve_publicamente() -> None:
    with TestClient(app) as client:
        headers = _login(client, "admin")
        producto = _crear_producto(client, headers)

        subida = client.post(
            f"/api/v1/productos/{producto['id']}/foto",
            headers=headers,
            files={"archivo": ("foto.png", PNG_1X1, "image/png")},
        )
        assert subida.status_code == 200, subida.text
        foto_url = subida.json()["foto_url"]
        assert foto_url.startswith("/static/uploads/productos/")

        archivo = client.get(foto_url)
        assert archivo.status_code == 200
        assert archivo.content == PNG_1X1

        # Una segunda foto reemplaza a la anterior y borra el archivo viejo.
        anterior = _FOTOS_DIR / foto_url.rsplit("/", 1)[-1]
        segunda = client.post(
            f"/api/v1/productos/{producto['id']}/foto",
            headers=headers,
            files={"archivo": ("foto2.png", PNG_1X1, "image/png")},
        )
        assert segunda.status_code == 200, segunda.text
        assert segunda.json()["foto_url"] != foto_url
        assert not anterior.exists()


def test_foto_rechaza_tipo_invalido_y_roles_sin_permiso() -> None:
    with TestClient(app) as client:
        admin = _login(client, "admin")
        producto = _crear_producto(client, admin)
        vendedor = _login(client, "vendedor")

        invalido = client.post(
            f"/api/v1/productos/{producto['id']}/foto",
            headers=admin,
            files={"archivo": ("nota.txt", b"no soy una imagen", "text/plain")},
        )
        assert invalido.status_code == 400
        assert "JPG" in invalido.json()["detail"]

        sin_permiso = client.post(
            f"/api/v1/productos/{producto['id']}/foto",
            headers=vendedor,
            files={"archivo": ("foto.png", PNG_1X1, "image/png")},
        )
        assert sin_permiso.status_code == 403
