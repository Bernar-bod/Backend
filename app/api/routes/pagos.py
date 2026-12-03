from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.pago import Pago
from app.models.pedido import Pedido
from app.models.usuario import Usuario
from app.schemas.pedido import CierreCaja
from app.services.comprobantes import generar_comprobante_pdf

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


@router.get(
    "/{pago_id}/comprobante",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def descargar_comprobante(
    pago_id: int,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Genera el comprobante PDF de un pago (RF-17, CA-12).

    Puede descargarlo el personal de la librería y el cliente dueño del pedido.
    """
    pago = db.scalar(
        select(Pago)
        .where(Pago.id == pago_id)
        .options(
            selectinload(Pago.usuario),
            selectinload(Pago.pedido).selectinload(Pedido.cliente),
            selectinload(Pago.pedido).selectinload(Pedido.pagos),
        )
    )
    if pago is None or pago.pedido is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pago no encontrado.",
        )

    pedido = pago.pedido
    if current_user.rol == "cliente" and pedido.cliente_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puedes consultar comprobantes de otro cliente.",
        )

    pdf = generar_comprobante_pdf(pago, pedido)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="comprobante-{pago.id}.pdf"',
            "Cache-Control": "no-store",
        },
    )
