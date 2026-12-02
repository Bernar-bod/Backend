"""Crea los datos de demostración de PaperControl.

Uso:
    .venv\\Scripts\\python.exe -m app.db.seed
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.detalle_pedido import DetallePedido
from app.models.movimiento_inventario import MovimientoInventario
from app.models.pedido import Pedido
from app.models.producto import Producto
from app.models.usuario import Usuario

DEMO_USERS: list[dict[str, str]] = [
    {
        "nombre": "Ana Torres",
        "email": "admin@papercontrol.com",
        "password": "Admin123!",
        "rol": "administrador",
    },
    {
        "nombre": "Carlos Pérez",
        "email": "vendedor@papercontrol.com",
        "password": "Vendedor123!",
        "rol": "vendedor",
    },
    {
        "nombre": "María López",
        "email": "cliente@papercontrol.com",
        "password": "Cliente123!",
        "rol": "cliente",
    },
]

DEMO_PRODUCTOS: list[dict[str, object]] = [
    {
        "codigo": "PC-001",
        "nombre": "Cuaderno argollado 100 hojas",
        "descripcion": "Cuaderno universitario con argollas metálicas.",
        "categoria": "Cuadernos",
        "precio": Decimal("12500.00"),
        "stock": 40,
        "stock_minimo": 5,
    },
    {
        "codigo": "PC-002",
        "nombre": "Esfero negro tinta gel",
        "descripcion": "Bolígrafo de tinta gel de secado rápido.",
        "categoria": "Escritura",
        "precio": Decimal("2500.00"),
        "stock": 120,
        "stock_minimo": 20,
    },
    {
        "codigo": "PC-003",
        "nombre": "Resma de papel carta",
        "descripcion": "Resma de 500 hojas, 75 g.",
        "categoria": "Papelería",
        "precio": Decimal("18500.00"),
        "stock": 15,
        "stock_minimo": 3,
    },
    {
        "codigo": "PC-004",
        "nombre": "Colores x12",
        "descripcion": "Caja de 12 colores de madera.",
        "categoria": "Escolar",
        "precio": Decimal("9500.00"),
        "stock": 25,
        "stock_minimo": 5,
    },
    {
        "codigo": "PC-005",
        "nombre": "Mochila escolar",
        "descripcion": "Mochila impermeable con compartimento para portátil.",
        "categoria": "Morrales",
        "precio": Decimal("65000.00"),
        "stock": 8,
        "stock_minimo": 2,
    },
]

# Pedidos de ejemplo del cliente: (estado, días atrás, [(código, cantidad), ...])
DEMO_PEDIDOS: list[dict[str, object]] = [
    {
        "estado": "entregado",
        "dias": 18,
        "items": [("PC-001", 2), ("PC-002", 3)],
    },
    {
        "estado": "preparado",
        "dias": 6,
        "items": [("PC-003", 1), ("PC-004", 1)],
    },
    {
        "estado": "pendiente",
        "dias": 1,
        "items": [("PC-005", 1)],
    },
]


def seed_users(db: Session) -> int:
    """Inserta los usuarios que falten. Devuelve cuántos se crearon."""
    created = 0
    for data in DEMO_USERS:
        exists = db.scalar(select(Usuario).where(Usuario.email == data["email"]))
        if exists is not None:
            print(f"Ya existe: {data['email']} ({data['rol']})")
            continue

        db.add(
            Usuario(
                nombre=data["nombre"],
                email=data["email"],
                password_hash=hash_password(data["password"]),
                rol=data["rol"],
                activo=True,
            )
        )
        created += 1
        print(f"Creado: {data['email']} ({data['rol']})")
    return created


def seed_productos(db: Session) -> int:
    """Inserta los productos de demostración que falten."""
    created = 0
    for data in DEMO_PRODUCTOS:
        exists = db.scalar(select(Producto).where(Producto.codigo == data["codigo"]))
        if exists is not None:
            continue

        db.add(Producto(**data))
        created += 1
        print(f"Producto: {data['codigo']} - {data['nombre']}")
    return created


def seed_pedidos(db: Session) -> int:
    """Crea el historial de ejemplo del cliente si todavía no tiene pedidos."""
    cliente = db.scalar(select(Usuario).where(Usuario.email == "cliente@papercontrol.com"))
    vendedor = db.scalar(select(Usuario).where(Usuario.email == "vendedor@papercontrol.com"))
    if cliente is None or vendedor is None:
        print("No se crearon pedidos: faltan el cliente o el vendedor de demostración.")
        return 0

    ya_tiene = db.scalar(select(Pedido.id).where(Pedido.cliente_id == cliente.id).limit(1))
    if ya_tiene is not None:
        print(f"El cliente {cliente.email} ya tiene pedidos.")
        return 0

    productos = {
        producto.codigo: producto for producto in db.scalars(select(Producto)).all()
    }
    now = datetime.now(timezone.utc)
    created = 0

    for data in DEMO_PEDIDOS:
        items = [(codigo, cantidad) for codigo, cantidad in data["items"]]  # type: ignore[misc]
        if any(codigo not in productos for codigo, _ in items):
            print(f"Se omite un pedido: falta algún producto de {items}.")
            continue

        total = sum(
            (productos[codigo].precio * cantidad for codigo, cantidad in items),
            Decimal("0.00"),
        )
        pedido = Pedido(
            cliente_id=cliente.id,
            vendedor_id=vendedor.id,
            estado=data["estado"],
            total=total,
            created_at=now - timedelta(days=int(data["dias"])),  # type: ignore[arg-type]
            updated_at=now - timedelta(days=int(data["dias"])),  # type: ignore[arg-type]
        )
        db.add(pedido)
        db.flush()

        for codigo, cantidad in items:
            producto = productos[codigo]
            db.add(
                DetallePedido(
                    pedido_id=pedido.id,
                    producto_id=producto.id,
                    cantidad=cantidad,
                    precio_unitario=producto.precio,
                    subtotal=producto.precio * cantidad,
                )
            )

        created += 1
        print(f"Pedido: {data['estado']} por ${total:,.2f}")

    return created


def seed_movimientos(db: Session) -> int:
    """Crea el movimiento de stock inicial de los productos que no tengan kardex."""
    admin = db.scalar(select(Usuario).where(Usuario.email == "admin@papercontrol.com"))
    if admin is None:
        print("No se crearon movimientos: falta el administrador de demostración.")
        return 0

    created = 0
    for producto in db.scalars(select(Producto)).all():
        tiene = db.scalar(
            select(MovimientoInventario.id)
            .where(MovimientoInventario.producto_id == producto.id)
            .limit(1)
        )
        if tiene is not None or producto.stock <= 0:
            continue

        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                usuario_id=admin.id,
                tipo="entrada",
                cantidad=producto.stock,
                stock_anterior=0,
                stock_nuevo=producto.stock,
                motivo="Stock inicial",
            )
        )
        created += 1

    return created


def main() -> None:
    with SessionLocal() as db:
        usuarios = seed_users(db)
        db.commit()

        productos = seed_productos(db)
        db.commit()

        pedidos = seed_pedidos(db)
        db.commit()

        movimientos = seed_movimientos(db)
        db.commit()

    print(
        f"Resumen: {usuarios} usuarios, {productos} productos, {pedidos} pedidos "
        f"y {movimientos} movimientos nuevos."
    )


if __name__ == "__main__":
    main()
