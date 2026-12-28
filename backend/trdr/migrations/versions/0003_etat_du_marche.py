"""État du marché dans les réglages (JSON plus long que 255 caractères), compte test toujours automatique.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("settings") as batch:
        batch.alter_column("value", type_=sa.Text(), existing_type=sa.String(255), existing_nullable=False)
    op.execute("DELETE FROM settings WHERE key = 'mode:test'")


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'market:%'")
    with op.batch_alter_table("settings") as batch:
        batch.alter_column("value", type_=sa.String(255), existing_type=sa.Text(), existing_nullable=False)
