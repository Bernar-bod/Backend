"""fecha de vencimiento del pedido (RF-20)

Revision ID: 0002_fecha_vencimiento
Revises: 0001_initial_schema
Create Date: 2026-12-02 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0002_fecha_vencimiento"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("pedido", sa.Column("fecha_vencimiento", sa.Date(), nullable=True))
    op.add_column(
        "pedido",
        sa.Column("recordatorio_enviado_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("pedido", "recordatorio_enviado_at")
    op.drop_column("pedido", "fecha_vencimiento")
