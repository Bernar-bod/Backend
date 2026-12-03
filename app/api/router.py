from fastapi import APIRouter

from app.api.routes import (
    auth,
    health,
    inventario,
    pagos,
    pedidos,
    productos,
    reportes,
    usuarios,
)

router = APIRouter(prefix="/api/v1")
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(pedidos.router)
router.include_router(pagos.router)
router.include_router(usuarios.router)
router.include_router(productos.router)
router.include_router(inventario.router)
router.include_router(reportes.router)
