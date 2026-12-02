from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class PedidoResumen(BaseModel):
    """Resumen de un pedido para listados e historial."""

    id: int
    estado: str
    total: Decimal
    created_at: datetime
    items: int
    cliente_id: int
    cliente_nombre: str | None = None
