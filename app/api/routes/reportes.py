from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.detalle_pedido import DetallePedido
from app.models.pago import Pago
from app.models.pedido import Pedido
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.schemas.pedido import PedidoResumen
from app.schemas.reporte import (
    CuentasPorCobrarOut,
    ProductoRotacion,
    ResumenVentasOut,
    RotacionOut,
    VentaDia,
)

router = APIRouter(prefix="/reportes", tags=["Reportes"])

ZONA = ZoneInfo("America/Bogota")


def _inicio_utc(dia: date) -> datetime:
    """Medianoche de Bogotá expresada en UTC, para comparar `created_at`."""
    return datetime.combine(dia, time.min, tzinfo=ZONA).astimezone(timezone.utc)


@router.get("/ventas", response_model=ResumenVentasOut)
def ventas(
    dias: int = Query(default=14, ge=1, le=90),
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> ResumenVentasOut:
    """Totales de ventas cobradas por día, semana y mes (RF-22, CA-15)."""
    hoy = datetime.now(ZONA).date()
    desde = hoy - timedelta(days=dias - 1)
    inicio = _inicio_utc(desde)
    fin = _inicio_utc(hoy + timedelta(days=1))

    pagos = db.scalars(
        select(Pago).where(Pago.created_at >= inicio, Pago.created_at < fin)
    ).all()

    serie = {
        desde + timedelta(days=indice): [Decimal("0.00"), 0]
        for indice in range(dias)
    }
    inicio_semana = hoy - timedelta(days=hoy.weekday())
    inicio_mes = hoy.replace(day=1)
    hoy_total = semana_total = mes_total = Decimal("0.00")

    for pago in pagos:
        fecha_pago = pago.created_at.astimezone(ZONA).date()
        dia = serie.setdefault(fecha_pago, [Decimal("0.00"), 0])
        dia[0] += pago.monto
        dia[1] += 1

        if fecha_pago == hoy:
            hoy_total += pago.monto
        if inicio_semana <= fecha_pago <= hoy:
            semana_total += pago.monto
        if inicio_mes <= fecha_pago <= hoy:
            mes_total += pago.monto

    return ResumenVentasOut(
        hoy=hoy_total,
        semana=semana_total,
        mes=mes_total,
        desde=desde,
        hasta=hoy,
        total_periodo=sum((pago.monto for pago in pagos), Decimal("0.00")),
        serie=[
            VentaDia(fecha=fecha, total=valores[0], pagos=valores[1])
            for fecha, valores in sorted(serie.items())
        ],
    )


@router.get("/productos", response_model=RotacionOut)
def rotacion_productos(
    limite: int = Query(default=8, ge=1, le=50),
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> RotacionOut:
    """Más vendidos y baja rotación según pedidos entregados (RF-23, CA-22)."""
    filas = db.execute(
        select(DetallePedido, Producto)
        .join(Producto, Producto.id == DetallePedido.producto_id)
        .join(Pedido, Pedido.id == DetallePedido.pedido_id)
        .where(Pedido.estado == "entregado")
    ).all()

    acumulado: dict[int, ProductoRotacion] = {}
    for detalle, producto in filas:
        actual = acumulado.get(producto.id)
        if actual is None:
            acumulado[producto.id] = ProductoRotacion(
                producto_id=producto.id,
                codigo=producto.codigo,
                nombre=producto.nombre,
                cantidad=detalle.cantidad,
                total=detalle.subtotal,
            )
        else:
            actual.cantidad += detalle.cantidad
            actual.total += detalle.subtotal

    mas_vendidos = sorted(
        acumulado.values(), key=lambda item: (item.cantidad, item.total), reverse=True
    )[:limite]

    productos_activos = db.scalars(
        select(Producto).where(Producto.activo.is_(True))
    ).all()
    baja_rotacion = sorted(
        (
            ProductoRotacion(
                producto_id=producto.id,
                codigo=producto.codigo,
                nombre=producto.nombre,
                cantidad=acumulado[producto.id].cantidad
                if producto.id in acumulado
                else 0,
                total=acumulado[producto.id].total
                if producto.id in acumulado
                else Decimal("0.00"),
            )
            for producto in productos_activos
        ),
        key=lambda item: (item.cantidad, item.total, item.nombre),
    )[:limite]

    return RotacionOut(mas_vendidos=mas_vendidos, baja_rotacion=baja_rotacion)


@router.get("/cuentas-por-cobrar", response_model=CuentasPorCobrarOut)
def cuentas_por_cobrar(
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> CuentasPorCobrarOut:
    """Pedidos con saldo pendiente y total por cobrar (RF-24, CA-23)."""
    pedidos = db.scalars(
        select(Pedido)
        .where(Pedido.estado != "cancelado")
        .options(
            selectinload(Pedido.pagos),
            selectinload(Pedido.cliente),
            selectinload(Pedido.detalles),
        )
        .order_by(Pedido.created_at.asc(), Pedido.id.asc())
    ).all()

    resumenes: list[PedidoResumen] = []
    total = Decimal("0.00")
    for pedido in pedidos:
        pagado = sum((pago.monto for pago in pedido.pagos), Decimal("0.00"))
        saldo = pedido.total - pagado
        if saldo <= 0:
            continue
        total += saldo
        resumenes.append(
            PedidoResumen(
                id=pedido.id,
                estado=pedido.estado,
                total=pedido.total,
                total_pagado=pagado,
                saldo=saldo,
                created_at=pedido.created_at,
                fecha_vencimiento=pedido.fecha_vencimiento,
                items=len(pedido.detalles),
                cliente_id=pedido.cliente_id,
                cliente_nombre=pedido.cliente.nombre if pedido.cliente else None,
            )
        )

    return CuentasPorCobrarOut(
        total=total,
        cantidad=len(resumenes),
        pedidos=resumenes,
    )
