from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.pedido import PedidoResumen


class VentaDia(BaseModel):
    fecha: date
    total: Decimal
    pagos: int


class ResumenVentasOut(BaseModel):
    """Ventas cobradas por día, semana y mes (RF-22)."""

    hoy: Decimal
    semana: Decimal
    mes: Decimal
    desde: date
    hasta: date
    total_periodo: Decimal
    serie: list[VentaDia] = Field(default_factory=list)


class ProductoRotacion(BaseModel):
    producto_id: int
    codigo: str
    nombre: str
    cantidad: int
    total: Decimal


class RotacionOut(BaseModel):
    """Productos más vendidos y de baja rotación (RF-23)."""

    mas_vendidos: list[ProductoRotacion] = Field(default_factory=list)
    baja_rotacion: list[ProductoRotacion] = Field(default_factory=list)


class CuentasPorCobrarOut(BaseModel):
    """Pedidos con saldo pendiente y total por cobrar (RF-24)."""

    total: Decimal
    cantidad: int
    pedidos: list[PedidoResumen] = Field(default_factory=list)
