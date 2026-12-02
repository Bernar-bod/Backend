"""SQLAlchemy models package.

Import all models so Alembic/autogenerate and metadata discovery see them.
"""

from app.models.detalle_pedido import DetallePedido
from app.models.movimiento_inventario import MovimientoInventario
from app.models.pago import Pago
from app.models.pedido import Pedido
from app.models.producto import Producto
from app.models.usuario import Usuario

__all__ = [
    "Usuario",
    "Producto",
    "Pedido",
    "DetallePedido",
    "Pago",
    "MovimientoInventario",
]
