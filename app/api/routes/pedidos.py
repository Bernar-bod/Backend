from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.detalle_pedido import DetallePedido
from app.models.movimiento_inventario import MovimientoInventario
from app.models.pago import Pago
from app.models.pedido import Pedido
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.schemas.pedido import (
    DetallePedidoOut,
    PagoCreate,
    PagoOut,
    PedidoCreate,
    PedidoEstadoIn,
    PedidoOut,
    PedidoResumen,
    PedidoVencimientoIn,
)
from app.services import notificaciones
from app.services.recordatorios import enviar_recordatorios_vencidos

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])

# Transiciones permitidas después de creado el pedido (RF-12, CA-10).
TRANSICIONES: dict[str, set[str]] = {
    "pendiente": {"cancelado"},
    "confirmado": {"preparado", "cancelado"},
    "preparado": {"entregado", "cancelado"},
    "entregado": set(),
    "cancelado": set(),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _totales(pedido: Pedido) -> tuple[Decimal, Decimal]:
    """Devuelve (pagado, saldo). El saldo nunca es negativo (RNF-07)."""
    pagado = sum((pago.monto for pago in pedido.pagos), Decimal("0.00"))
    saldo = pedido.total - pagado
    if saldo < 0:
        saldo = Decimal("0.00")
    return pagado, saldo


def _to_resumen(pedido: Pedido, incluir_cliente: bool = False) -> PedidoResumen:
    pagado, saldo = _totales(pedido)
    return PedidoResumen(
        id=pedido.id,
        estado=pedido.estado,
        total=pedido.total,
        total_pagado=pagado,
        saldo=saldo,
        created_at=pedido.created_at,
        fecha_vencimiento=pedido.fecha_vencimiento,
        items=len(pedido.detalles),
        cliente_id=pedido.cliente_id,
        cliente_nombre=pedido.cliente.nombre if incluir_cliente and pedido.cliente else None,
    )


def _to_out(pedido: Pedido) -> PedidoOut:
    pagado, saldo = _totales(pedido)
    return PedidoOut(
        id=pedido.id,
        estado=pedido.estado,
        total=pedido.total,
        total_pagado=pagado,
        saldo=saldo,
        created_at=pedido.created_at,
        fecha_vencimiento=pedido.fecha_vencimiento,
        updated_at=pedido.updated_at,
        items=len(pedido.detalles),
        cliente_id=pedido.cliente_id,
        cliente_nombre=pedido.cliente.nombre if pedido.cliente else None,
        vendedor_id=pedido.vendedor_id,
        vendedor_nombre=pedido.vendedor.nombre if pedido.vendedor else None,
        detalles=[
            DetallePedidoOut(
                producto_id=detalle.producto_id,
                codigo=detalle.producto.codigo if detalle.producto else "",
                nombre=detalle.producto.nombre if detalle.producto else "Producto eliminado",
                cantidad=detalle.cantidad,
                precio_unitario=detalle.precio_unitario,
                subtotal=detalle.subtotal,
                foto_url=detalle.producto.foto_url if detalle.producto else None,
            )
            for detalle in pedido.detalles
        ],
        pagos=[
            PagoOut(
                id=pago.id,
                monto=pago.monto,
                metodo=pago.metodo,
                referencia=pago.referencia,
                created_at=pago.created_at,
                usuario_id=pago.usuario_id,
                usuario_nombre=pago.usuario.nombre if pago.usuario else None,
            )
            for pago in pedido.pagos
        ],
    )


def _obtener_pedido(db: Session, pedido_id: int) -> Pedido:
    pedido = db.scalar(
        select(Pedido)
        .where(Pedido.id == pedido_id)
        .options(
            selectinload(Pedido.cliente),
            selectinload(Pedido.vendedor),
            selectinload(Pedido.detalles).selectinload(DetallePedido.producto),
            selectinload(Pedido.pagos).selectinload(Pago.usuario),
        )
    )
    if pedido is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido no encontrado.",
        )
    return pedido


def _verificar_acceso(pedido: Pedido, usuario: Usuario) -> None:
    if usuario.rol == "cliente" and pedido.cliente_id != usuario.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No puedes consultar pedidos de otro cliente.",
        )


def _reponer_stock(db: Session, pedido: Pedido, usuario: Usuario) -> None:
    """Devuelve al inventario lo descontado, dejando rastro en el kardex."""
    producto_ids = [detalle.producto_id for detalle in pedido.detalles]
    productos = {
        producto.id: producto
        for producto in db.scalars(
            select(Producto).where(Producto.id.in_(producto_ids)).with_for_update()
        ).all()
    }
    for detalle in pedido.detalles:
        producto = productos.get(detalle.producto_id)
        if producto is None:
            continue
        anterior = producto.stock
        producto.stock = anterior + detalle.cantidad
        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                usuario_id=usuario.id,
                tipo="entrada",
                cantidad=detalle.cantidad,
                stock_anterior=anterior,
                stock_nuevo=producto.stock,
                motivo=f"Cancelación del pedido #{pedido.id}",
            )
        )


def _notificar_cliente(pedido: Pedido, mensaje: notificaciones.Mensaje) -> None:
    """Envía una push al cliente del pedido sin afectar la transacción."""
    cliente = pedido.cliente
    if cliente is not None:
        notificaciones.notificar_usuario(cliente, mensaje)


def _alertar_stock_minimo(db: Session, productos: list[Producto]) -> None:
    """Avisa a los administradores cuando un producto toca su stock mínimo (RF-21)."""
    if not productos:
        return
    tokens = [
        usuario.fcm_token
        for usuario in db.scalars(
            select(Usuario).where(
                Usuario.rol == "administrador",
                Usuario.activo.is_(True),
                Usuario.fcm_token.is_not(None),
            )
        ).all()
        if usuario.fcm_token
    ]
    if not tokens:
        return
    for producto in productos:
        notificaciones.enviar(tokens, notificaciones.mensaje_stock_minimo(producto))


# ---------------------------------------------------------------------------
# Consultas
# ---------------------------------------------------------------------------
@router.get("/mios", response_model=list[PedidoResumen])
def listar_mis_pedidos(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PedidoResumen]:
    """Devuelve únicamente los pedidos de la persona autenticada (CA-17)."""
    pedidos = db.scalars(
        select(Pedido)
        .where(Pedido.cliente_id == current_user.id)
        .options(
            selectinload(Pedido.detalles),
            selectinload(Pedido.pagos),
        )
        .order_by(Pedido.created_at.desc(), Pedido.id.desc())
    ).all()
    return [_to_resumen(pedido) for pedido in pedidos]


@router.get("", response_model=list[PedidoResumen])
def listar_pedidos(
    estado: str | None = None,
    con_saldo: bool = False,
    _: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> list[PedidoResumen]:
    """Lista todos los pedidos con filtro opcional (CA-02, RF-24)."""
    if estado is not None and estado not in {
        "pendiente",
        "confirmado",
        "preparado",
        "entregado",
        "cancelado",
    }:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Estado de pedido no válido.",
        )

    stmt = (
        select(Pedido)
        .options(
            selectinload(Pedido.detalles),
            selectinload(Pedido.pagos),
            selectinload(Pedido.cliente),
        )
        .order_by(Pedido.created_at.desc(), Pedido.id.desc())
    )
    if estado is not None:
        stmt = stmt.where(Pedido.estado == estado)

    resumenes = [_to_resumen(pedido, incluir_cliente=True) for pedido in db.scalars(stmt).all()]
    if con_saldo:
        resumenes = [resumen for resumen in resumenes if resumen.saldo > 0]
    return resumenes


@router.post("/recordatorios")
def ejecutar_recordatorios(
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Envía los recordatorios de saldos vencidos (RF-20, CA-21)."""
    enviados = enviar_recordatorios_vencidos(db)
    return {"recordatorios_enviados": enviados}


@router.get("/{pedido_id}", response_model=PedidoOut)
def obtener_pedido(
    pedido_id: int,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PedidoOut:
    """Detalle con productos, abonos y saldo (CA-20)."""
    pedido = _obtener_pedido(db, pedido_id)
    _verificar_acceso(pedido, current_user)
    return _to_out(pedido)


# ---------------------------------------------------------------------------
# Creación y estados
# ---------------------------------------------------------------------------
@router.post("", response_model=PedidoOut, status_code=status.HTTP_201_CREATED)
def crear_pedido(
    payload: PedidoCreate,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PedidoOut:
    """Crea un pedido pendiente a partir del carrito (RF-11, CA-08)."""
    if current_user.rol == "cliente":
        if payload.cliente_id is not None and payload.cliente_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No puedes crear pedidos para otro cliente.",
            )
        cliente_id = current_user.id
    else:
        if payload.cliente_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Indica el cliente para el que se crea el pedido.",
            )
        cliente = db.get(Usuario, payload.cliente_id)
        if cliente is None or not cliente.activo:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cliente no encontrado.",
            )
        if cliente.rol != "cliente":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El pedido debe pertenecer a un usuario con rol cliente.",
            )
        cliente_id = cliente.id

    vistos: set[int] = set()
    for item in payload.items:
        if item.producto_id in vistos:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Un producto no puede repetirse en el carrito.",
            )
        vistos.add(item.producto_id)

    productos = {
        producto.id: producto
        for producto in db.scalars(
            select(Producto).where(
                Producto.id.in_(vistos),
                Producto.activo.is_(True),
            )
        ).all()
    }
    if len(productos) != len(vistos):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Uno o más productos no existen o están dados de baja.",
        )

    for item in payload.items:
        producto = productos[item.producto_id]
        if producto.stock < item.cantidad:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Stock insuficiente para {producto.nombre}: "
                    f"disponible {producto.stock}, solicitado {item.cantidad}."
                ),
            )

    pedido = Pedido(
        cliente_id=cliente_id,
        vendedor_id=current_user.id if current_user.rol != "cliente" else None,
        estado="pendiente",
        total=Decimal("0.00"),
        fecha_vencimiento=(
            payload.fecha_vencimiento if current_user.rol != "cliente" else None
        ),
    )
    db.add(pedido)
    db.flush()

    total = Decimal("0.00")
    for item in payload.items:
        producto = productos[item.producto_id]
        subtotal = producto.precio * item.cantidad
        total += subtotal
        db.add(
            DetallePedido(
                pedido_id=pedido.id,
                producto_id=producto.id,
                cantidad=item.cantidad,
                precio_unitario=producto.precio,
                subtotal=subtotal,
            )
        )

    pedido.total = total
    db.commit()
    return _to_out(_obtener_pedido(db, pedido.id))


@router.post("/{pedido_id}/confirmar", response_model=PedidoOut)
def confirmar_pedido(
    pedido_id: int,
    current_user: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> PedidoOut:
    """Confirma y descuenta stock de forma atómica (RF-13, CA-09)."""
    pedido = db.scalar(select(Pedido).where(Pedido.id == pedido_id).with_for_update())
    if pedido is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido no encontrado.",
        )
    if pedido.estado != "pendiente":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo se puede confirmar un pedido pendiente.",
        )

    detalles = db.scalars(
        select(DetallePedido).where(DetallePedido.pedido_id == pedido.id)
    ).all()
    if not detalles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El pedido no tiene productos.",
        )

    productos = {
        producto.id: producto
        for producto in db.scalars(
            select(Producto)
            .where(Producto.id.in_([detalle.producto_id for detalle in detalles]))
            .with_for_update()
        ).all()
    }

    faltantes = [
        f"{productos[detalle.producto_id].nombre} (disponible {productos[detalle.producto_id].stock})"
        for detalle in detalles
        if detalle.producto_id in productos
        and productos[detalle.producto_id].stock < detalle.cantidad
    ]
    if len(productos) != len({detalle.producto_id for detalle in detalles}):
        faltantes.append("uno o más productos ya no existen")
    if faltantes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stock insuficiente para confirmar: " + "; ".join(faltantes) + ".",
        )

    alertas_stock: list[Producto] = []
    for detalle in detalles:
        producto = productos[detalle.producto_id]
        anterior = producto.stock
        producto.stock = anterior - detalle.cantidad
        if anterior > producto.stock_minimo >= producto.stock:
            alertas_stock.append(producto)
        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                usuario_id=current_user.id,
                tipo="salida",
                cantidad=-detalle.cantidad,
                stock_anterior=anterior,
                stock_nuevo=producto.stock,
                motivo=f"Pedido #{pedido.id} confirmado",
            )
        )

    pedido.estado = "confirmado"
    pedido.vendedor_id = current_user.id
    db.commit()

    actualizado = _obtener_pedido(db, pedido.id)
    _notificar_cliente(
        actualizado, notificaciones.mensaje_estado_pedido(actualizado, "confirmado")
    )
    _alertar_stock_minimo(db, alertas_stock)
    return _to_out(actualizado)


@router.post("/{pedido_id}/estado", response_model=PedidoOut)
def cambiar_estado(
    pedido_id: int,
    payload: PedidoEstadoIn,
    current_user: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> PedidoOut:
    """Aplica transiciones válidas; cancelar repone el stock (RF-12, CA-10)."""
    pedido = db.scalar(select(Pedido).where(Pedido.id == pedido_id).with_for_update())
    if pedido is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido no encontrado.",
        )

    permitidos = TRANSICIONES.get(pedido.estado, set())
    if payload.estado not in permitidos:
        if pedido.estado == "entregado":
            detalle = "Un pedido entregado no se puede cancelar ni cambiar."
        elif pedido.estado == "cancelado":
            detalle = "El pedido ya está cancelado."
        else:
            detalle = (
                f"No se puede pasar de '{pedido.estado}' a '{payload.estado}'."
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=detalle,
        )

    if payload.estado == "cancelado" and pedido.estado in {"confirmado", "preparado"}:
        _reponer_stock(db, pedido, current_user)

    pedido.estado = payload.estado
    db.commit()

    actualizado = _obtener_pedido(db, pedido.id)
    _notificar_cliente(
        actualizado,
        notificaciones.mensaje_estado_pedido(actualizado, payload.estado),
    )
    return _to_out(actualizado)


@router.patch("/{pedido_id}/vencimiento", response_model=PedidoOut)
def actualizar_vencimiento(
    pedido_id: int,
    payload: PedidoVencimientoIn,
    _: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> PedidoOut:
    """Define o quita la fecha de pago acordada (RF-20)."""
    pedido = _obtener_pedido(db, pedido_id)
    pedido.fecha_vencimiento = payload.fecha_vencimiento
    if (
        payload.fecha_vencimiento is None
        or payload.fecha_vencimiento > date.today()
    ):
        pedido.recordatorio_enviado_at = None
    db.commit()
    return _to_out(_obtener_pedido(db, pedido.id))


# ---------------------------------------------------------------------------
# Pagos y abonos
# ---------------------------------------------------------------------------
@router.post("/{pedido_id}/pagos", response_model=PedidoOut)
def registrar_pago(
    pedido_id: int,
    payload: PagoCreate,
    current_user: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> PedidoOut:
    """Registra un pago total o parcial y recalcula el saldo (RF-15/16, CA-11)."""
    pedido = db.scalar(select(Pedido).where(Pedido.id == pedido_id).with_for_update())
    if pedido is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pedido no encontrado.",
        )
    if pedido.estado == "cancelado":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se pueden registrar pagos de un pedido cancelado.",
        )

    pagado = db.scalar(
        select(func.coalesce(func.sum(Pago.monto), 0)).where(Pago.pedido_id == pedido.id)
    )
    saldo = pedido.total - Decimal(str(pagado or 0))
    if saldo < 0:
        saldo = Decimal("0.00")

    if saldo <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El pedido ya está pagado por completo.",
        )
    if payload.monto > saldo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "El abono supera el saldo pendiente "
                f"(${saldo:,.2f})."
            ),
        )

    db.add(
        Pago(
            pedido_id=pedido.id,
            usuario_id=current_user.id,
            monto=payload.monto,
            metodo=payload.metodo,
            referencia=payload.referencia,
        )
    )
    db.commit()

    actualizado = _obtener_pedido(db, pedido.id)
    nuevo_saldo = saldo - payload.monto
    if nuevo_saldo < 0:
        nuevo_saldo = Decimal("0.00")
    _notificar_cliente(
        actualizado,
        notificaciones.mensaje_pago_registrado(
            actualizado, payload.monto, nuevo_saldo
        ),
    )
    return _to_out(actualizado)
