from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.detalle_pedido import DetallePedido
    from app.models.pago import Pago
    from app.models.usuario import Usuario


class Pedido(Base):
    __tablename__ = "pedido"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"), nullable=False, index=True)
    vendedor_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"), nullable=True, index=True)
    estado: Mapped[str] = mapped_column(
        Enum(
            "pendiente",
            "confirmado",
            "preparado",
            "entregado",
            "cancelado",
            name="estado_pedido",
            native_enum=False,
            length=20,
        ),
        nullable=False,
        default="pendiente",
        server_default="pendiente",
    )
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0.00"), server_default="0")
    fecha_vencimiento: Mapped[date | None] = mapped_column(Date, nullable=True)
    recordatorio_enviado_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    cliente: Mapped["Usuario"] = relationship("Usuario", back_populates="pedidos_cliente", foreign_keys=[cliente_id])
    vendedor: Mapped["Usuario | None"] = relationship(
        "Usuario", back_populates="pedidos_vendedor", foreign_keys=[vendedor_id]
    )
    detalles: Mapped[list["DetallePedido"]] = relationship("DetallePedido", back_populates="pedido")
    pagos: Mapped[list["Pago"]] = relationship("Pago", back_populates="pedido")
