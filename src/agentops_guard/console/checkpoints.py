"""Durable LangGraph checkpoints, so incidents waiting for a human survive an API restart.

They live next to the console data: a second SQLite file (`console.db` ->
`console.checkpoints.db`) or, on PostgreSQL, extra tables in the same database.
"""
import sqlite3
from pathlib import Path

from sqlalchemy.engine import make_url


def make_checkpointer(database_url: str):
    """Return a checkpointer, or None if LangGraph has none for this database: approvals are
    then executed by the console service instead of by resuming the graph."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        if not url.database or url.database == ":memory:":
            from langgraph.checkpoint.memory import InMemorySaver
            return InMemorySaver()
        from langgraph.checkpoint.sqlite import SqliteSaver
        path = Path(url.database).with_suffix(".checkpoints.db")
        return SqliteSaver(sqlite3.connect(path, check_same_thread=False))
    if url.get_backend_name() == "postgresql":
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
        pool = ConnectionPool(dsn, min_size=1, max_size=4, open=True, check=ConnectionPool.check_connection,
                              kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
        saver = PostgresSaver(pool)
        saver.setup()  # creates its tables on first use
        return saver
    return None
