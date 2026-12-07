from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, String, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.movimiento_inventario import MovimientoInventario
    from app.models.pago import Pago
    from app.models.pedido import Pedido


class Usuario(Base):
    __tablename__ = "usuario"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    rol: Mapped[str] = mapped_column(
        Enum("administrador", "vendedor", "cliente", name="rol_usuario", native_enum=False, length=20),
        nullable=False,
    )
    telefono: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fcm_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reset_token_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reset_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    pedidos_cliente: Mapped[list["Pedido"]] = relationship(
        "Pedido", back_populates="cliente", foreign_keys="Pedido.cliente_id"
    )
    pedidos_vendedor: Mapped[list["Pedido"]] = relationship(
        "Pedido", back_populates="vendedor", foreign_keys="Pedido.vendedor_id"
    )
    pagos: Mapped[list["Pago"]] = relationship("Pago", back_populates="usuario")
    movimientos_inventario: Mapped[list["MovimientoInventario"]] = relationship(
        "MovimientoInventario", back_populates="usuario"
    )
