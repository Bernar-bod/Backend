"""Envío de notificaciones push (RF-19, RF-20, RF-21).

La integración real usa Firebase Cloud Messaging. Mientras no exista un
proyecto Firebase ni su cuenta de servicio, el módulo funciona con un
notificador no-op: registra el intento y no interrumpe el flujo de negocio.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class Mensaje:
    """Contenido de una notificación push."""

    titulo: str
    cuerpo: str
    datos: dict[str, str] = field(default_factory=dict)


class Notificador:
    """Interfaz mínima que deben cumplir los notificadores."""

    nombre = "base"

    def enviar(self, tokens: list[str], mensaje: Mensaje) -> int:
        raise NotImplementedError


class NotificadorNoOp(Notificador):
    """Notificador de reserva: solo registra en el log."""

    nombre = "noop"

    def enviar(self, tokens: list[str], mensaje: Mensaje) -> int:
        if tokens:
            logger.info(
                "Notificación '%s' no enviada (push desactivado) a %s dispositivo(s): %s",
                mensaje.titulo,
                len(tokens),
                mensaje.cuerpo,
            )
        return 0


class NotificadorFCM(Notificador):
    """Notificador real basado en firebase-admin."""

    nombre = "fcm"

    def __init__(self, firebase_app) -> None:
        self._app = firebase_app

    def enviar(self, tokens: list[str], mensaje: Mensaje) -> int:
        from firebase_admin import messaging

        tokens_unicos = [token for token in dict.fromkeys(tokens) if token]
        if not tokens_unicos:
            return 0

        enviado = 0
        for inicio in range(0, len(tokens_unicos), 500):
            lote = tokens_unicos[inicio : inicio + 500]
            carga = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title=mensaje.titulo,
                    body=mensaje.cuerpo,
                ),
                data=mensaje.datos or None,
                tokens=lote,
            )
            respuesta = messaging.send_each_for_multicast(carga, app=self._app)
            enviado += respuesta.success_count
            for intento, resultado in enumerate(respuesta.responses):
                if not resultado.success:
                    logger.warning(
                        "No se pudo notificar al token %s: %s",
                        lote[intento][:12],
                        resultado.exception,
                    )
        return enviado


def _crear_notificador() -> Notificador:
    if not settings.fcm_enabled:
        return NotificadorNoOp()

    ruta = settings.firebase_credentials_file
    if not ruta or not Path(ruta).is_file():
        logger.warning(
            "FCM está activado pero no se encontró la cuenta de servicio (%s). "
            "Se usarán notificaciones no-op.",
            ruta,
        )
        return NotificadorNoOp()

    try:
        import firebase_admin
        from firebase_admin import credentials
    except ImportError:
        logger.warning(
            "FCM está activado pero falta el paquete firebase-admin. "
            "Se usarán notificaciones no-op."
        )
        return NotificadorNoOp()

    try:
        firebase_app = firebase_admin.get_app()
    except ValueError:
        firebase_app = firebase_admin.initialize_app(
            credentials.Certificate(ruta)
        )
    return NotificadorFCM(firebase_app)


_notificador: Notificador | None = None


def get_notificador() -> Notificador:
    """Devuelve el notificador configurado (se crea una sola vez)."""
    global _notificador
    if _notificador is None:
        _notificador = _crear_notificador()
    return _notificador


def reset_notificador() -> None:
    """Permite a las pruebas (o a un cambio de configuración) recrearlo."""
    global _notificador
    _notificador = None


def enviar(tokens: list[str], mensaje: Mensaje) -> int:
    """Envía un mensaje y nunca propaga errores de la integración."""
    try:
        return get_notificador().enviar(tokens, mensaje)
    except Exception:  # noqa: BLE001 - una push fallida no debe romper la API
        logger.exception("Error inesperado al enviar una notificación push")
        return 0


def notificar_usuario(usuario, mensaje: Mensaje) -> int:
    """Envía a un usuario si tiene token registrado."""
    token = getattr(usuario, "fcm_token", None)
    if not token:
        return 0
    return enviar([token], mensaje)


# ---------------------------------------------------------------------------
# Mensajes de negocio
# ---------------------------------------------------------------------------
_ESTADOS = {
    "pendiente": "Pendiente",
    "confirmado": "Confirmado",
    "preparado": "Preparado",
    "entregado": "Entregado",
    "cancelado": "Cancelado",
}


def mensaje_estado_pedido(pedido, estado: str) -> Mensaje:
    etiqueta = _ESTADOS.get(estado, estado.capitalize())
    return Mensaje(
        titulo="Actualización de tu pedido",
        cuerpo=f"Tu pedido #{pedido.id} ahora está {etiqueta.lower()}.",
        datos={
            "tipo": "estado_pedido",
            "pedido_id": str(pedido.id),
            "estado": estado,
        },
    )


def mensaje_pago_registrado(pedido, monto, saldo) -> Mensaje:
    return Mensaje(
        titulo="Pago registrado",
        cuerpo=(
            f"Registramos un abono de ${monto:,.2f} al pedido #{pedido.id}. "
            f"Saldo pendiente: ${saldo:,.2f}."
        ),
        datos={
            "tipo": "pago",
            "pedido_id": str(pedido.id),
            "saldo": f"{saldo:.2f}",
        },
    )


def mensaje_recordatorio_saldo(pedido, saldo) -> Mensaje:
    return Mensaje(
        titulo="Recordatorio de saldo pendiente",
        cuerpo=(
            f"Tu pedido #{pedido.id} tiene un saldo de ${saldo:,.2f}. "
            "Acércate a la librería para completar el pago."
        ),
        datos={
            "tipo": "recordatorio_saldo",
            "pedido_id": str(pedido.id),
            "saldo": f"{saldo:.2f}",
        },
    )


def mensaje_stock_minimo(producto) -> Mensaje:
    return Mensaje(
        titulo="Producto en stock mínimo",
        cuerpo=(
            f"{producto.nombre} ({producto.codigo}) está en {producto.stock} "
            f"unidades, en o por debajo del mínimo ({producto.stock_minimo})."
        ),
        datos={
            "tipo": "stock_minimo",
            "producto_id": str(producto.id),
        },
    )
