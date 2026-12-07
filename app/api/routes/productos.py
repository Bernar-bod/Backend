from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.models.movimiento_inventario import MovimientoInventario
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.schemas.producto import (
    AjusteStock,
    MovimientoOut,
    ProductoCreate,
    ProductoOut,
    ProductoUpdate,
)

router = APIRouter(prefix="/productos", tags=["Catálogo"])

# RF-05: las fotos tomadas con la cámara se guardan en el servidor.
_FOTOS_DIR = Path(__file__).resolve().parents[2] / "static" / "uploads" / "productos"
_FOTO_PREFIJO = "/static/uploads/productos/"
_FOTO_TIPOS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
_FOTO_MAX_BYTES = 5 * 1024 * 1024


def _to_producto_out(producto: Producto) -> ProductoOut:
    return ProductoOut(
        id=producto.id,
        codigo=producto.codigo,
        nombre=producto.nombre,
        descripcion=producto.descripcion,
        categoria=producto.categoria,
        precio=producto.precio,
        stock=producto.stock,
        stock_minimo=producto.stock_minimo,
        proveedor=producto.proveedor,
        foto_url=producto.foto_url,
        activo=producto.activo,
        bajo_stock=producto.stock <= producto.stock_minimo,
        created_at=producto.created_at,
    )


def _buscar_producto(db: Session, producto_id: int) -> Producto:
    producto = db.get(Producto, producto_id)
    if producto is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El producto no existe.",
        )
    return producto


def _borrar_foto_anterior(foto_url: str | None) -> None:
    """Elimina del disco la foto subida anterior, sin tocar URLs externas."""
    if not foto_url or not foto_url.startswith(_FOTO_PREFIJO):
        return
    ruta = _FOTOS_DIR / foto_url.removeprefix(_FOTO_PREFIJO)
    try:
        ruta.unlink(missing_ok=True)
    except OSError:
        # Si el archivo está bloqueado no se interrumpe la actualización.
        pass


def _codigo_disponible(db: Session, codigo: str, excluir_id: int | None = None) -> bool:
    consulta = select(Producto.id).where(func.lower(Producto.codigo) == codigo.lower())
    if excluir_id is not None:
        consulta = consulta.where(Producto.id != excluir_id)
    return db.scalar(consulta.limit(1)) is None


@router.get("", response_model=list[ProductoOut])
def listar_productos(
    db: Session = Depends(get_db),
    q: str | None = Query(default=None, max_length=100, description="Búsqueda por nombre, código o categoría."),
    categoria: str | None = Query(default=None, max_length=100),
    incluir_inactivos: bool = Query(default=False),
    current_user: Usuario = Depends(get_current_user),
) -> list[ProductoOut]:
    """Catálogo con búsqueda y filtro por categoría (RF-04 / CA-03)."""
    consulta = select(Producto)

    if not (incluir_inactivos and current_user.rol == "administrador"):
        consulta = consulta.where(Producto.activo.is_(True))

    if q:
        patron = f"%{q.strip()}%"
        consulta = consulta.where(
            or_(
                Producto.nombre.ilike(patron),
                Producto.codigo.ilike(patron),
                Producto.categoria.ilike(patron),
            )
        )

    if categoria:
        consulta = consulta.where(func.lower(Producto.categoria) == categoria.strip().lower())

    productos = db.scalars(
        consulta.order_by(Producto.nombre, Producto.codigo)
    ).all()
    return [_to_producto_out(producto) for producto in productos]


@router.get("/categorias", response_model=list[str])
def listar_categorias(
    _: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[str]:
    """Categorías disponibles para el filtro del catálogo."""
    categorias = db.scalars(
        select(Producto.categoria)
        .where(Producto.activo.is_(True))
        .distinct()
        .order_by(Producto.categoria)
    ).all()
    return list(categorias)


@router.get("/codigo/{codigo}", response_model=ProductoOut)
def obtener_producto_por_codigo(
    codigo: str,
    _: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProductoOut:
    """Busca un producto activo por su código de barras (RF-08 / CA-05)."""
    limpio = codigo.strip()
    if not limpio:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El código de barras está vacío.",
        )

    producto = db.scalar(
        select(Producto).where(
            func.lower(Producto.codigo) == limpio.lower(),
            Producto.activo.is_(True),
        )
    )
    if producto is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No hay un producto registrado con ese código.",
        )
    return _to_producto_out(producto)


@router.get("/{producto_id}", response_model=ProductoOut)
def obtener_producto(
    producto_id: int,
    current_user: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProductoOut:
    """Ficha del producto (RF-05 / CA-18)."""
    producto = _buscar_producto(db, producto_id)
    if not producto.activo and current_user.rol not in ("administrador", "vendedor"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El producto no existe.",
        )
    return _to_producto_out(producto)


@router.post("", response_model=ProductoOut, status_code=status.HTTP_201_CREATED)
def crear_producto(
    datos: ProductoCreate,
    admin: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> ProductoOut:
    """Alta de producto; los campos obligatorios los valida Pydantic (CA-04)."""
    if not _codigo_disponible(db, datos.codigo):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un producto con ese código.",
        )

    producto = Producto(**datos.model_dump(), activo=True)
    db.add(producto)
    db.commit()
    db.refresh(producto)

    if producto.stock > 0:
        db.add(
            MovimientoInventario(
                producto_id=producto.id,
                usuario_id=admin.id,
                tipo="entrada",
                cantidad=producto.stock,
                stock_anterior=0,
                stock_nuevo=producto.stock,
                motivo="Stock inicial",
            )
        )
        db.commit()

    return _to_producto_out(producto)


@router.put("/{producto_id}", response_model=ProductoOut)
def actualizar_producto(
    producto_id: int,
    datos: ProductoUpdate,
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> ProductoOut:
    """Edición de producto (RF-06). El stock se cambia solo con movimientos."""
    producto = _buscar_producto(db, producto_id)
    cambios = datos.model_dump(exclude_unset=True)

    nuevo_codigo = cambios.get("codigo")
    if nuevo_codigo and not _codigo_disponible(db, nuevo_codigo, excluir_id=producto.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un producto con ese código.",
        )

    for campo, valor in cambios.items():
        setattr(producto, campo, valor)

    db.commit()
    db.refresh(producto)
    return _to_producto_out(producto)


@router.post("/{producto_id}/foto", response_model=ProductoOut)
def subir_foto_producto(
    producto_id: int,
    archivo: UploadFile = File(..., description="Foto JPG, PNG o WebP de hasta 5 MB."),
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> ProductoOut:
    """Sube la foto del producto tomada con la cámara (RF-05 / CA-18)."""
    producto = _buscar_producto(db, producto_id)

    tipo = (archivo.content_type or "").split(";")[0].strip().lower()
    extension = _FOTO_TIPOS.get(tipo)
    if extension is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La foto debe ser una imagen JPG, PNG o WebP.",
        )

    contenido = archivo.file.read(_FOTO_MAX_BYTES + 1)
    if not contenido:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La foto está vacía.",
        )
    if len(contenido) > _FOTO_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="La foto supera el límite de 5 MB.",
        )

    _FOTOS_DIR.mkdir(parents=True, exist_ok=True)
    nombre = f"{producto.id}-{uuid4().hex}{extension}"
    ruta = _FOTOS_DIR / nombre
    ruta.write_bytes(contenido)

    anterior = producto.foto_url
    producto.foto_url = f"{_FOTO_PREFIJO}{nombre}"
    try:
        db.commit()
    except Exception:
        ruta.unlink(missing_ok=True)
        db.rollback()
        raise
    db.refresh(producto)
    _borrar_foto_anterior(anterior)
    return _to_producto_out(producto)


@router.delete("/{producto_id}", status_code=status.HTTP_204_NO_CONTENT)
def dar_de_baja_producto(
    producto_id: int,
    _: Usuario = Depends(require_roles("administrador")),
    db: Session = Depends(get_db),
) -> Response:
    """Baja lógica: el producto deja de mostrarse en el catálogo (RF-06)."""
    producto = _buscar_producto(db, producto_id)
    producto.activo = False
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{producto_id}/ajustes", response_model=MovimientoOut)
def ajustar_stock(
    producto_id: int,
    datos: AjusteStock,
    current_user: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> MovimientoOut:
    """Registra entrada, salida o ajuste de inventario y actualiza el kardex.

    RF-07 / RF-09 / RF-10 con CA-07 y CA-19: el stock nunca queda negativo y
    todo cambio genera un movimiento con producto, cantidad, fecha y usuario.
    """
    producto = _buscar_producto(db, producto_id)
    anterior = producto.stock

    if datos.tipo == "entrada":
        if datos.cantidad <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="La cantidad de una entrada debe ser mayor que cero.",
            )
        nuevo = anterior + datos.cantidad
        cantidad_movimiento = datos.cantidad
    elif datos.tipo == "salida":
        if datos.cantidad <= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="La cantidad de una salida debe ser mayor que cero.",
            )
        if datos.cantidad > anterior:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Stock insuficiente: solo hay {anterior} unidades.",
            )
        nuevo = anterior - datos.cantidad
        cantidad_movimiento = -datos.cantidad
    else:  # ajuste por inventario físico
        nuevo = datos.cantidad
        cantidad_movimiento = nuevo - anterior

    producto.stock = nuevo
    movimiento = MovimientoInventario(
        producto_id=producto.id,
        usuario_id=current_user.id,
        tipo=datos.tipo,
        cantidad=cantidad_movimiento,
        stock_anterior=anterior,
        stock_nuevo=nuevo,
        motivo=datos.motivo,
    )
    db.add(movimiento)
    db.commit()
    db.refresh(movimiento)

    return MovimientoOut(
        id=movimiento.id,
        producto_id=movimiento.producto_id,
        usuario_id=movimiento.usuario_id,
        usuario_nombre=current_user.nombre,
        tipo=movimiento.tipo,
        cantidad=movimiento.cantidad,
        stock_anterior=movimiento.stock_anterior,
        stock_nuevo=movimiento.stock_nuevo,
        motivo=movimiento.motivo,
        created_at=movimiento.created_at,
    )


@router.get("/{producto_id}/movimientos", response_model=list[MovimientoOut])
def listar_movimientos(
    producto_id: int,
    _: Usuario = Depends(require_roles("administrador", "vendedor")),
    db: Session = Depends(get_db),
) -> list[MovimientoOut]:
    """Kardex del producto, del movimiento más reciente al más antiguo (RF-10)."""
    _buscar_producto(db, producto_id)
    movimientos = db.scalars(
        select(MovimientoInventario)
        .where(MovimientoInventario.producto_id == producto_id)
        .options(selectinload(MovimientoInventario.usuario))
        .order_by(MovimientoInventario.created_at.desc(), MovimientoInventario.id.desc())
    ).all()

    return [
        MovimientoOut(
            id=movimiento.id,
            producto_id=movimiento.producto_id,
            usuario_id=movimiento.usuario_id,
            usuario_nombre=movimiento.usuario.nombre if movimiento.usuario else None,
            tipo=movimiento.tipo,
            cantidad=movimiento.cantidad,
            stock_anterior=movimiento.stock_anterior,
            stock_nuevo=movimiento.stock_nuevo,
            motivo=movimiento.motivo,
            created_at=movimiento.created_at,
        )
        for movimiento in movimientos
    ]
