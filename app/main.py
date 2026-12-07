from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.router import router as api_router
from app.api.routes.health import router as health_router
from app.api.routes.legal import router as legal_router
from app.core.config import settings

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_STATIC_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="PaperControl Móvil API",
    version="0.1.0",
    docs_url="/docs",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Fotos de productos y páginas legales
app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")

# Public health endpoint at root
app.include_router(health_router)
# Páginas legales públicas requeridas por Google Play
app.include_router(legal_router)
# Versioned API router (empty for Day 1, ready for modules)
app.include_router(api_router)
