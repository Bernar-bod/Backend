from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.pedido import Pedido
    from app.models.usuario import Usuario


class Pago(Base):
    __tablename__ = "pago"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedido.id"), nullable=False, index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"), nullable=False, index=True)
    monto: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    metodo: Mapped[str] = mapped_column(
        Enum(
            "efectivo",
            "transferencia",
            "deposito",
            name="metodo_pago",
            native_enum=False,
            length=20,
        ),
        nullable=False,
        default="efectivo",
        server_default="efectivo",
    )
    referencia: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    pedido: Mapped["Pedido"] = relationship("Pedido", back_populates="pagos")
    usuario: Mapped["Usuario"] = relationship("Usuario", back_populates="pagos")
