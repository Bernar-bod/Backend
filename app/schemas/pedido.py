from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

MetodoPago = Literal["efectivo", "transferencia", "deposito"]


class DetallePedidoIn(BaseModel):
    producto_id: int = Field(gt=0)
    cantidad: int = Field(gt=0, le=9999)


class PedidoCreate(BaseModel):
    """Carrito enviado por el cliente o por el personal de la librería."""

    items: list[DetallePedidoIn] = Field(min_length=1, max_length=100)
    cliente_id: int | None = Field(
        default=None,
        gt=0,
        description="Solo administrador/vendedor: cliente para el que se crea el pedido.",
    )
    fecha_vencimiento: date | None = Field(
        default=None,
        description="Solo administrador/vendedor: fecha de pago acordada (RF-20).",
    )


class PedidoVencimientoIn(BaseModel):
    """Fecha de vencimiento del saldo de un pedido."""

    fecha_vencimiento: date | None = None


class PedidoEstadoIn(BaseModel):
    """Cambio de estado manual. La confirmación tiene su propio endpoint."""

    estado: Literal["preparado", "entregado", "cancelado"]


class PagoCreate(BaseModel):
    monto: Decimal = Field(gt=0)
    metodo: MetodoPago = "efectivo"
    referencia: str | None = Field(default=None, max_length=120)


class PagoOut(BaseModel):
    id: int
    monto: Decimal
    metodo: str
    referencia: str | None = None
    created_at: datetime
    usuario_id: int
    usuario_nombre: str | None = None


class DetallePedidoOut(BaseModel):
    producto_id: int
    codigo: str
    nombre: str
    cantidad: int
    precio_unitario: Decimal
    subtotal: Decimal
    foto_url: str | None = None


class PedidoResumen(BaseModel):
    """Resumen de un pedido para listados e historial."""

    id: int
    estado: str
    total: Decimal
    total_pagado: Decimal = Decimal("0.00")
    saldo: Decimal = Decimal("0.00")
    created_at: datetime
    fecha_vencimiento: date | None = None
    items: int
    cliente_id: int
    cliente_nombre: str | None = None


class PedidoOut(PedidoResumen):
    """Pedido completo con detalles, abonos y saldo pendiente (CA-20)."""

    updated_at: datetime
    vendedor_id: int | None = None
    vendedor_nombre: str | None = None
    detalles: list[DetallePedidoOut] = Field(default_factory=list)
    pagos: list[PagoOut] = Field(default_factory=list)


class CierreCaja(BaseModel):
    fecha: str
    total: Decimal
    cantidad_pagos: int
    por_metodo: dict[str, Decimal]
