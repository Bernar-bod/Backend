from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ProductoBase(BaseModel):
    codigo: str = Field(min_length=1, max_length=50)
    nombre: str = Field(min_length=1, max_length=200)
    descripcion: str | None = Field(default=None, max_length=500)
    categoria: str = Field(min_length=1, max_length=100)
    precio: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    stock: int = Field(default=0, ge=0)
    stock_minimo: int = Field(default=0, ge=0)
    proveedor: str | None = Field(default=None, max_length=200)
    foto_url: str | None = Field(default=None, max_length=500)

    @field_validator("codigo", "nombre", "categoria")
    @classmethod
    def no_vacio(cls, value: str) -> str:
        limpio = value.strip()
        if not limpio:
            raise ValueError("Este campo es obligatorio.")
        return limpio

    @field_validator("descripcion", "proveedor", "foto_url")
    @classmethod
    def limpiar_opcionales(cls, value: str | None) -> str | None:
        if value is None:
            return None
        limpio = value.strip()
        return limpio or None


class ProductoCreate(ProductoBase):
    pass


class ProductoUpdate(BaseModel):
    codigo: str | None = Field(default=None, min_length=1, max_length=50)
    nombre: str | None = Field(default=None, min_length=1, max_length=200)
    descripcion: str | None = Field(default=None, max_length=500)
    categoria: str | None = Field(default=None, min_length=1, max_length=100)
    precio: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    stock_minimo: int | None = Field(default=None, ge=0)
    proveedor: str | None = Field(default=None, max_length=200)
    foto_url: str | None = Field(default=None, max_length=500)

    @field_validator("codigo", "nombre", "categoria")
    @classmethod
    def no_vacio(cls, value: str | None) -> str | None:
        if value is None:
            return None
        limpio = value.strip()
        if not limpio:
            raise ValueError("Este campo no puede quedar vacío.")
        return limpio

    @field_validator("descripcion", "proveedor", "foto_url")
    @classmethod
    def limpiar_opcionales(cls, value: str | None) -> str | None:
        if value is None:
            return None
        limpio = value.strip()
        return limpio or None


class ProductoOut(BaseModel):
    id: int
    codigo: str
    nombre: str
    descripcion: str | None
    categoria: str
    precio: Decimal
    stock: int
    stock_minimo: int
    proveedor: str | None
    foto_url: str | None
    activo: bool
    bajo_stock: bool
    created_at: datetime


class InventarioItem(ProductoOut):
    valor_stock: Decimal


class InventarioResumen(BaseModel):
    total_productos: int
    unidades: int
    valor_total: Decimal
    productos_bajo_stock: int


class MovimientoOut(BaseModel):
    id: int
    producto_id: int
    usuario_id: int
    usuario_nombre: str | None = None
    tipo: str
    cantidad: int
    stock_anterior: int
    stock_nuevo: int
    motivo: str | None
    created_at: datetime


class AjusteStock(BaseModel):
    """Movimiento de inventario solicitado por el personal.

    - ``entrada``: suma ``cantidad`` al stock actual.
    - ``salida``: resta ``cantidad``; se rechaza si no alcanza el stock.
    - ``ajuste``: fija el stock en ``cantidad`` (inventario físico).

    En el kardex la cantidad es con signo: positiva para entradas y negativa
    para salidas, de modo que la suma de movimientos coincide con el stock
    (CA-19).
    """

    tipo: Literal["entrada", "salida", "ajuste"]
    cantidad: int = Field(ge=0)
    motivo: str | None = Field(default=None, max_length=255)

    @field_validator("motivo")
    @classmethod
    def limpiar_motivo(cls, value: str | None) -> str | None:
        if value is None:
            return None
        limpio = value.strip()
        return limpio or None
