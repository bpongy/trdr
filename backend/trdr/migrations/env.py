"""Lancement des migrations : par l'API au démarrage (moteur fourni) ou par la commande `alembic`."""

from alembic import context
from sqlalchemy import create_engine

from trdr import models  # noqa: F401 — enregistre les tables
from trdr.db import Base

engine = context.config.attributes.get("engine")
if engine is None:
    from trdr.config import get_settings

    engine = create_engine(get_settings().database_url)

with engine.connect() as connection:
    # render_as_batch : SQLite ne sait pas modifier une table, Alembic la recrée
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
