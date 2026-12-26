"""Alembic environment: the schema is the SQLModel metadata of the console models."""
from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlmodel import SQLModel

from agentops_guard.console import db  # noqa: F401  (registers the tables)

config = context.config
target_metadata = SQLModel.metadata
if not config.get_main_option("sqlalchemy.url"):  # CLI use: same URL as the app
    config.set_main_option("sqlalchemy.url", db.database_url().replace("%", "%%"))


# Created and migrated by LangGraph on PostgreSQL (console/checkpoints.py), not by Alembic
LANGGRAPH_TABLES = {"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"}


def include_name(name, type_, parent_names):
    return not (type_ == "table" and name in LANGGRAPH_TABLES)


def run_migrations_offline() -> None:
    context.configure(url=config.get_main_option("sqlalchemy.url"), target_metadata=target_metadata,
                      literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = config.attributes.get("connection")
    if connectable is None:
        connectable = engine_from_config(config.get_section(config.config_ini_section, {}),
                                         prefix="sqlalchemy.", poolclass=pool.NullPool)
        with connectable.connect() as connection:
            _run(connection)
    else:
        _run(connectable)


def _run(connection) -> None:
    # render_as_batch: SQLite cannot ALTER columns, batch mode recreates the table
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True,
                      include_name=include_name)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
