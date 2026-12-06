"""Comptes test et réel : colonne `account` sur les signaux et les positions, mode par compte.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# La contrainte d'unicité d'origine n'a pas de nom : sous SQLite, Alembic la retrouve avec
# cette convention au moment de recréer la table ; ailleurs, on lit son nom dans la base.
OLD_COLUMNS = ["symbol", "timeframe", "candle_time"]
SQLITE_NAMING = {"uq": "uq_%(table_name)s_%(column_0_N_name)s"}
NEW_UNIQUE = "uq_signals_account_candle"
NEW_COLUMNS = ["account", *OLD_COLUMNS]


def upgrade() -> None:
    for table in ("signals", "positions"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("account", sa.String(8), nullable=False, server_default="test"))
            batch.create_index(f"ix_{table}_account", ["account"])

    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("signals", naming_convention=SQLITE_NAMING) as batch:
            batch.drop_constraint("uq_" + "_".join(["signals", *OLD_COLUMNS]), type_="unique")
            batch.create_unique_constraint(NEW_UNIQUE, NEW_COLUMNS)
    else:
        constraints = sa.inspect(bind).get_unique_constraints("signals")
        old = next(c["name"] for c in constraints if c["column_names"] == OLD_COLUMNS)
        op.drop_constraint(old, "signals", type_="unique")
        op.create_unique_constraint(NEW_UNIQUE, "signals", NEW_COLUMNS)

    op.execute("UPDATE settings SET key = 'mode:test' WHERE key = 'mode'")


def downgrade() -> None:
    op.execute("DELETE FROM signals WHERE account <> 'test'")
    op.execute("DELETE FROM positions WHERE account <> 'test'")
    op.execute("UPDATE settings SET key = 'mode' WHERE key = 'mode:test'")
    with op.batch_alter_table("signals") as batch:
        batch.drop_constraint(NEW_UNIQUE, type_="unique")
        batch.create_unique_constraint(None, OLD_COLUMNS)
    for table in ("signals", "positions"):
        with op.batch_alter_table(table) as batch:
            batch.drop_index(f"ix_{table}_account")
            batch.drop_column("account")
