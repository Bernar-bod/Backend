from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.pago import Pago
from app.schemas.pedido import CierreCaja

router = APIRouter(prefix="/pagos", tags=["Pagos"])


@router.get("/cierre", response_model=CierreCaja)
def cierre_de_caja(
    fecha: date | None = None,
    _=Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> CierreCaja:
    """Totales de pagos del día por método (RF-18, CA-13)."""
    dia = fecha or date.today()
    filas = db.execute(
        select(
            Pago.metodo,
            func.count(Pago.id),
            func.coalesce(func.sum(Pago.monto), 0),
        )
        .where(func.date(Pago.created_at) == dia)
        .group_by(Pago.metodo)
    ).all()

    por_metodo = {metodo: Decimal(str(total)) for metodo, _, total in filas}
    cantidad = sum(cantidad for _, cantidad, _ in filas)
    total = sum(por_metodo.values(), Decimal("0.00"))

    return CierreCaja(
        fecha=dia.isoformat(),
        total=total,
        cantidad_pagos=cantidad,
        por_metodo=por_metodo,
    )
