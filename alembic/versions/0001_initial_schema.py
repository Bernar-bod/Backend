"""initial schema

Revision ID: 0001_initial_schema
Revises: 
Create Date: 2026-12-01 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "usuario",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "rol",
            sa.Enum("administrador", "vendedor", "cliente", name="rol_usuario", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("telefono", sa.String(length=30), nullable=True),
        sa.Column("fcm_token", sa.String(length=255), nullable=True),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_usuario_email"), "usuario", ["email"], unique=True)

    op.create_table(
        "producto",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("codigo", sa.String(length=50), nullable=False),
        sa.Column("nombre", sa.String(length=200), nullable=False),
        sa.Column("descripcion", sa.String(length=500), nullable=True),
        sa.Column("categoria", sa.String(length=100), nullable=False),
        sa.Column("precio", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("stock", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("stock_minimo", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("proveedor", sa.String(length=200), nullable=True),
        sa.Column("foto_url", sa.String(length=500), nullable=True),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_producto_codigo"), "producto", ["codigo"], unique=True)

    op.create_table(
        "pedido",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=False),
        sa.Column("vendedor_id", sa.Integer(), nullable=True),
        sa.Column(
            "estado",
            sa.Enum(
                "pendiente",
                "confirmado",
                "preparado",
                "entregado",
                "cancelado",
                name="estado_pedido",
                native_enum=False,
                length=20,
            ),
            server_default="pendiente",
            nullable=False,
        ),
        sa.Column("total", sa.Numeric(precision=10, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["cliente_id"], ["usuario.id"]),
        sa.ForeignKeyConstraint(["vendedor_id"], ["usuario.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_pedido_cliente_id"), "pedido", ["cliente_id"], unique=False)
    op.create_index(op.f("ix_pedido_vendedor_id"), "pedido", ["vendedor_id"], unique=False)

    op.create_table(
        "detalle_pedido",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("pedido_id", sa.Integer(), nullable=False),
        sa.Column("producto_id", sa.Integer(), nullable=False),
        sa.Column("cantidad", sa.Integer(), nullable=False),
        sa.Column("precio_unitario", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("subtotal", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["pedido_id"], ["pedido.id"]),
        sa.ForeignKeyConstraint(["producto_id"], ["producto.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_detalle_pedido_pedido_id"), "detalle_pedido", ["pedido_id"], unique=False)
    op.create_index(op.f("ix_detalle_pedido_producto_id"), "detalle_pedido", ["producto_id"], unique=False)

    op.create_table(
        "pago",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("pedido_id", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.Column("monto", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column(
            "metodo",
            sa.Enum("efectivo", "transferencia", name="metodo_pago", native_enum=False, length=20),
            server_default="efectivo",
            nullable=False,
        ),
        sa.Column("referencia", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["pedido_id"], ["pedido.id"]),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuario.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_pago_pedido_id"), "pago", ["pedido_id"], unique=False)
    op.create_index(op.f("ix_pago_usuario_id"), "pago", ["usuario_id"], unique=False)

    op.create_table(
        "movimiento_inventario",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("producto_id", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.Column(
            "tipo",
            sa.Enum("entrada", "salida", "ajuste", name="tipo_movimiento", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("cantidad", sa.Integer(), nullable=False),
        sa.Column("stock_anterior", sa.Integer(), nullable=False),
        sa.Column("stock_nuevo", sa.Integer(), nullable=False),
        sa.Column("motivo", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["producto_id"], ["producto.id"]),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuario.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_movimiento_inventario_producto_id"), "movimiento_inventario", ["producto_id"], unique=False)
    op.create_index(op.f("ix_movimiento_inventario_usuario_id"), "movimiento_inventario", ["usuario_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_movimiento_inventario_usuario_id"), table_name="movimiento_inventario")
    op.drop_index(op.f("ix_movimiento_inventario_producto_id"), table_name="movimiento_inventario")
    op.drop_table("movimiento_inventario")

    op.drop_index(op.f("ix_pago_usuario_id"), table_name="pago")
    op.drop_index(op.f("ix_pago_pedido_id"), table_name="pago")
    op.drop_table("pago")

    op.drop_index(op.f("ix_detalle_pedido_producto_id"), table_name="detalle_pedido")
    op.drop_index(op.f("ix_detalle_pedido_pedido_id"), table_name="detalle_pedido")
    op.drop_table("detalle_pedido")

    op.drop_index(op.f("ix_pedido_vendedor_id"), table_name="pedido")
    op.drop_index(op.f("ix_pedido_cliente_id"), table_name="pedido")
    op.drop_table("pedido")

    op.drop_index(op.f("ix_producto_codigo"), table_name="producto")
    op.drop_table("producto")

    op.drop_index(op.f("ix_usuario_email"), table_name="usuario")
    op.drop_table("usuario")
