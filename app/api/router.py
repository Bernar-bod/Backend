from fastapi import APIRouter

from app.api.routes import auth, health, pedidos, usuarios

router = APIRouter(prefix="/api/v1")
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(pedidos.router)
router.include_router(usuarios.router)
