from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.pedido import Pedido
from app.models.usuario import Usuario
from app.schemas.pedido import PedidoResumen

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])


def _to_resumen(pedido: Pedido, incluir_cliente: bool = False) -> PedidoResumen:
    return PedidoResumen(
        id=pedido.id,
        estado=pedido.estado,
        total=pedido.total,
        created_at=pedido.created_at,
        items=len(pedido.detalles),
        cliente_id=pedido.cliente_id,
        cliente_nombre=pedido.cliente.nombre if incluir_cliente and pedido.cliente else None,
    )


@router.get("/mios", response_model=list[PedidoResumen])
def listar_mis_pedidos(
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PedidoResumen]:
    """Devuelve únicamente los pedidos de la persona autenticada (CA-17)."""
    pedidos = db.scalars(
        select(Pedido)
        .where(Pedido.cliente_id == current_user.id)
        .options(selectinload(Pedido.detalles))
        .order_by(Pedido.created_at.desc(), Pedido.id.desc())
    ).all()
    return [_to_resumen(pedido) for pedido in pedidos]


@router.get("", response_model=list[PedidoResumen])
def listar_pedidos(
    _: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> list[PedidoResumen]:
    """Lista todos los pedidos. Solo administrador y vendedor (CA-02)."""
    pedidos = db.scalars(
        select(Pedido)
        .options(selectinload(Pedido.detalles), selectinload(Pedido.cliente))
        .order_by(Pedido.created_at.desc(), Pedido.id.desc())
    ).all()
    return [_to_resumen(pedido, incluir_cliente=True) for pedido in pedidos]
