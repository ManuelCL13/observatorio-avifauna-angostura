"""Alembic environment.

Two ways in:
- From the app (``Database.migrate``): a live connection is passed in ``config.attributes``.
- From the CLI (``uv run alembic ...``): the DB path comes from the app settings
  (config.toml / OBS_* env), so CLI and app always target the same file.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from observatorio.config import load_settings
from observatorio.data.db import sqlite_url
from observatorio.data.models import Base

config = context.config
target_metadata = Base.metadata

if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)


def run_migrations_offline() -> None:
    context.configure(
        url=sqlite_url(load_settings().data.db_path),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    db_path = load_settings().data.db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(sqlite_url(db_path))
    with engine.connect() as connection:
        _run(connection)
    engine.dispose()


def _run(connection: object) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,  # SQLite cannot ALTER most things; batch mode recreates tables
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
