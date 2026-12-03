"""Recordatorios de saldos pendientes (RF-20 / CA-21)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.pedido import Pedido
from app.services import notificaciones


def _saldo(pedido: Pedido) -> Decimal:
    pagado = sum((pago.monto for pago in pedido.pagos), Decimal("0.00"))
    saldo = pedido.total - pagado
    return saldo if saldo > 0 else Decimal("0.00")


def enviar_recordatorios_vencidos(
    db: Session, hoy: date | None = None
) -> int:
    """Notifica a los clientes con saldo vencido. Devuelve cuántos se enviaron.

    Solo considera pedidos con fecha de vencimiento cumplida, saldo mayor a
    cero, que no estén cancelados y que no hayan recibido ya el recordatorio.
    """
    fecha = hoy or date.today()
    pedidos = db.scalars(
        select(Pedido)
        .where(
            Pedido.fecha_vencimiento.is_not(None),
            Pedido.fecha_vencimiento <= fecha,
            Pedido.recordatorio_enviado_at.is_(None),
            Pedido.estado != "cancelado",
        )
        .options(
            selectinload(Pedido.cliente),
            selectinload(Pedido.pagos),
        )
    ).all()

    enviados = 0
    for pedido in pedidos:
        saldo = _saldo(pedido)
        if saldo <= 0:
            continue
        enviados += notificaciones.notificar_usuario(
            pedido.cliente,
            notificaciones.mensaje_recordatorio_saldo(pedido, saldo),
        )
        pedido.recordatorio_enviado_at = datetime.now(timezone.utc)

    if pedidos:
        db.commit()
    return enviados
