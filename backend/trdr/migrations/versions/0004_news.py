"""Actualités ETH notées par l'IA.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "news",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("url", sa.String(1000), nullable=False, unique=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=False),
        sa.Column("impact", sa.Integer(), nullable=True),
        sa.Column("direction", sa.String(8), nullable=True),
        sa.Column("summary", sa.String(1000), nullable=True),
        sa.Column("notified", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_news_published_at", "news", ["published_at"])


def downgrade() -> None:
    op.drop_table("news")
