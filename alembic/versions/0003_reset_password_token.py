"""token para recuperar contraseña

Revision ID: 0003_reset_password_token
Revises: 0002_fecha_vencimiento
Create Date: 2026-12-07 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0003_reset_password_token"
down_revision: Union[str, Sequence[str], None] = "0002_fecha_vencimiento"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("usuario", sa.Column("reset_token_hash", sa.String(length=255), nullable=True))
    op.add_column(
        "usuario",
        sa.Column("reset_token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("usuario", "reset_token_expires_at")
    op.drop_column("usuario", "reset_token_hash")
