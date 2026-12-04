from html import escape
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.core.config import settings

router = APIRouter(tags=["Legal"])

_STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


def _optional_item(label: str, value: str) -> str:
    """Devuelve un <li> solo cuando el dato de contacto está configurado."""
    cleaned = value.strip()
    if not cleaned:
        return ""
    return f"<li><strong>{label}:</strong> {escape(cleaned)}</li>"


def _render(template_name: str) -> str:
    template = (_STATIC_DIR / template_name).read_text(encoding="utf-8")
    nit = settings.negocio_nit.strip()
    replacements = {
        "{{negocio_nombre}}": escape(settings.negocio_nombre),
        "{{negocio_nit_linea}}": f", RUC/NIT {escape(nit)}" if nit else "",
        "{{privacidad_email}}": escape(settings.privacidad_email),
        "{{privacidad_telefono_linea}}": _optional_item(
            "Teléfono", settings.privacidad_telefono
        ),
        "{{privacidad_direccion_linea}}": _optional_item(
            "Dirección", settings.privacidad_direccion
        ),
    }
    for token, value in replacements.items():
        template = template.replace(token, value)
    return template


@router.get("/privacidad", response_class=HTMLResponse, include_in_schema=False)
def politica_privacidad() -> str:
    """Publica la política de privacidad requerida por Google Play."""
    return _render("privacidad.html")


@router.get("/eliminar-cuenta", response_class=HTMLResponse, include_in_schema=False)
def eliminar_cuenta() -> str:
    """Publica las instrucciones para eliminar la cuenta (Google Play)."""
    return _render("eliminar-cuenta.html")
