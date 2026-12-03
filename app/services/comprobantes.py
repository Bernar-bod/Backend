"""Comprobante de pago en PDF (RF-17, CA-12).

El PDF se genera en el servidor para que sea idéntico en la app móvil y en el
panel web. La app solo descarga los bytes y los comparte.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fpdf import FPDF

from app.models.pago import Pago
from app.models.pedido import Pedido

ZONA = ZoneInfo("America/Bogota")
METODOS = {
    "efectivo": "Efectivo",
    "transferencia": "Transferencia",
    "deposito": "Depósito",
}
ESTADOS = {
    "pendiente": "Pendiente",
    "confirmado": "Confirmado",
    "preparado": "Preparado",
    "entregado": "Entregado",
    "cancelado": "Cancelado",
}


def _texto(valor: object) -> str:
    """Adapta el texto a las fuentes base del PDF (Latin-1)."""
    texto = str(valor)
    return texto.encode("latin-1", "replace").decode("latin-1")


def _fecha(valor: datetime | None) -> str:
    if valor is None:
        return "—"
    fecha = valor if valor.tzinfo is not None else valor.replace(tzinfo=timezone.utc)
    return fecha.astimezone(ZONA).strftime("%d/%m/%Y %H:%M")


def _dinero(valor: Decimal | int | float) -> str:
    return "$ " + f"{Decimal(str(valor)):,.2f}".replace(",", "X").replace(
        ".", ","
    ).replace("X", ".")


def generar_comprobante_pdf(pago: Pago, pedido: Pedido) -> bytes:
    """Construye el comprobante de un pago con los saldos del pedido."""
    pagado = sum((item.monto for item in pedido.pagos), Decimal("0.00"))
    saldo = pedido.total - pagado
    if saldo < 0:
        saldo = Decimal("0.00")

    pdf = FPDF(unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_margins(18, 18, 18)

    # Encabezado
    pdf.set_fill_color(128, 66, 235)
    pdf.rect(0, 0, 210, 32, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_xy(18, 9)
    pdf.cell(120, 8, _texto("PaperControl Móvil"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        120,
        6,
        _texto("Librería Nacional · Comprobante de pago"),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    # Número y fecha
    pdf.set_y(42)
    pdf.set_text_color(30, 30, 30)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 8, _texto(f"Comprobante CP-{pago.id:06d}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(90, 90, 90)
    pdf.cell(
        0,
        6,
        _texto(f"Emitido el {_fecha(datetime.now(timezone.utc))}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.ln(4)
    pdf.set_draw_color(225, 225, 225)
    pdf.line(18, pdf.get_y(), 192, pdf.get_y())
    pdf.ln(5)

    # Datos del pago en dos columnas
    filas = [
        ("Cliente", pedido.cliente.nombre if pedido.cliente else f"Usuario {pedido.cliente_id}"),
        ("Correo", pedido.cliente.email if pedido.cliente else "—"),
        ("Pedido", f"#{pedido.id}"),
        ("Estado del pedido", ESTADOS.get(pedido.estado, pedido.estado)),
        ("Fecha del pago", _fecha(pago.created_at)),
        ("Método de pago", METODOS.get(pago.metodo, pago.metodo)),
        ("Referencia", pago.referencia or "Sin referencia"),
        ("Registrado por", pago.usuario.nombre if pago.usuario else "—"),
    ]
    pdf.set_font("Helvetica", "", 10)
    for etiqueta, valor in filas:
        pdf.set_text_color(120, 120, 120)
        pdf.cell(42, 7, _texto(etiqueta), new_x="RIGHT", new_y="TOP")
        pdf.set_text_color(30, 30, 30)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, _texto(valor), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)

    pdf.ln(4)
    pdf.set_draw_color(225, 225, 225)
    pdf.line(18, pdf.get_y(), 192, pdf.get_y())
    pdf.ln(6)

    # Monto del pago
    pdf.set_fill_color(245, 241, 255)
    pdf.set_draw_color(128, 66, 235)
    pdf.rect(18, pdf.get_y(), 174, 22, style="DF")
    pdf.set_xy(23, pdf.get_y() + 4)
    pdf.set_text_color(90, 60, 160)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 5, _texto("Monto pagado"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(23)
    pdf.set_text_color(70, 30, 140)
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 9, _texto(_dinero(pago.monto)), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)

    # Resumen del pedido
    pdf.set_text_color(30, 30, 30)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, _texto("Resumen del pedido"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(235, 235, 235)
    pdf.set_font("Helvetica", "", 10)
    resumen = [
        ("Total del pedido", _dinero(pedido.total)),
        ("Total pagado", _dinero(pagado)),
        ("Saldo pendiente", _dinero(saldo)),
    ]
    for etiqueta, valor in resumen:
        pdf.set_text_color(90, 90, 90)
        pdf.cell(90, 7, _texto(etiqueta), border="B", new_x="RIGHT", new_y="TOP")
        pdf.set_text_color(30, 30, 30)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, _texto(valor), border="B", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)

    if saldo > 0 and pedido.fecha_vencimiento is not None:
        pdf.ln(4)
        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(150, 90, 0)
        pdf.multi_cell(
            0,
            6,
            _texto(
                "Recuerda: el saldo pendiente vence el "
                f"{pedido.fecha_vencimiento.strftime('%d/%m/%Y')}."
            ),
        )

    # Pie
    pdf.set_y(258)
    pdf.set_draw_color(225, 225, 225)
    pdf.line(18, pdf.get_y(), 192, pdf.get_y())
    pdf.ln(3)
    pdf.set_text_color(120, 120, 120)
    pdf.set_font("Helvetica", "", 8)
    pdf.multi_cell(
        0,
        5,
        _texto(
            "Este comprobante acredita el pago registrado en PaperControl Móvil. "
            "Conserva el documento para cualquier reclamación."
        ),
        align="C",
    )

    return bytes(pdf.output())
