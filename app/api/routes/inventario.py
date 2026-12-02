from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.schemas.producto import InventarioItem, InventarioResumen

router = APIRouter(prefix="/inventario", tags=["Inventario"])


def _to_item(producto: Producto) -> InventarioItem:
    return InventarioItem(
        id=producto.id,
        codigo=producto.codigo,
        nombre=producto.nombre,
        descripcion=producto.descripcion,
        categoria=producto.categoria,
        precio=producto.precio,
        stock=producto.stock,
        stock_minimo=producto.stock_minimo,
        proveedor=producto.proveedor,
        foto_url=producto.foto_url,
        activo=producto.activo,
        bajo_stock=producto.stock <= producto.stock_minimo,
        valor_stock=producto.precio * producto.stock,
        created_at=producto.created_at,
    )


@router.get("", response_model=list[InventarioItem])
def consultar_inventario(
    _: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=100),
    solo_bajo_stock: bool = Query(default=False),
) -> list[InventarioItem]:
    """Existencias de cada producto para el personal (RF-07 / CA-19)."""
    consulta = select(Producto).where(Producto.activo.is_(True))

    if q:
        patron = f"%{q.strip()}%"
        consulta = consulta.where(
            or_(
                Producto.nombre.ilike(patron),
                Producto.codigo.ilike(patron),
                Producto.categoria.ilike(patron),
            )
        )

    if solo_bajo_stock:
        consulta = consulta.where(Producto.stock <= Producto.stock_minimo)

    productos = db.scalars(consulta.order_by(Producto.nombre)).all()
    return [_to_item(producto) for producto in productos]


@router.get("/resumen", response_model=InventarioResumen)
def resumen_inventario(
    _: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> InventarioResumen:
    """Totales del inventario y cantidad de productos en stock mínimo (CA-06)."""
    total_productos = db.scalar(
        select(func.count(Producto.id)).where(Producto.activo.is_(True))
    ) or 0
    unidades = db.scalar(
        select(func.coalesce(func.sum(Producto.stock), 0)).where(Producto.activo.is_(True))
    ) or 0
    valor_total = db.scalar(
        select(func.coalesce(func.sum(Producto.precio * Producto.stock), 0)).where(
            Producto.activo.is_(True)
        )
    ) or Decimal("0")
    bajo_stock = db.scalar(
        select(func.count(Producto.id)).where(
            Producto.activo.is_(True),
            Producto.stock <= Producto.stock_minimo,
        )
    ) or 0

    return InventarioResumen(
        total_productos=int(total_productos),
        unidades=int(unidades),
        valor_total=valor_total,
        productos_bajo_stock=int(bajo_stock),
    )


@router.get("/alertas", response_model=list[InventarioItem])
def alertas_stock_minimo(
    _: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> list[InventarioItem]:
    """Productos cuya existencia llegó al stock mínimo (RF-09 / CA-06)."""
    productos = db.scalars(
        select(Producto)
        .where(
            Producto.activo.is_(True),
            Producto.stock <= Producto.stock_minimo,
        )
        .order_by(Producto.stock, Producto.nombre)
    ).all()
    return [_to_item(producto) for producto in productos]
