"""État du robot par marché : une clé de réglage par marché suivi.

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Jusqu'ici un seul marché : ETH/USDT. L'état publié (market:*) est réécrit par le robot.
    op.execute("UPDATE settings SET key = 'last_evaluated_candle:ETH/USDT' WHERE key = 'last_evaluated_candle'")
    op.execute("DELETE FROM settings WHERE key IN ('market:live', 'market:odds')")


def downgrade() -> None:
    op.execute("UPDATE settings SET key = 'last_evaluated_candle' WHERE key = 'last_evaluated_candle:ETH/USDT'")
    op.execute("DELETE FROM settings WHERE key LIKE 'last_evaluated_candle:%' OR key LIKE 'market:%'")
