from sqlalchemy import create_engine, pool

import app.models  # noqa: F401 - register every mapped table
from alembic import context
from app.core.config import get_settings
from app.db.base import Base


def managed(name, kind, parents):
    # These four tables have their own versioned migrations in LangGraph.
    return kind != "table" or name not in {
        "checkpoint_migrations",
        "checkpoints",
        "checkpoint_blobs",
        "checkpoint_writes",
    }


def run_migrations():
    url = (
        context.config.attributes.get("database_url")
        or get_settings().database_url.get_secret_value()
    )
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(url, poolclass=pool.NullPool, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=Base.metadata, include_name=managed
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
