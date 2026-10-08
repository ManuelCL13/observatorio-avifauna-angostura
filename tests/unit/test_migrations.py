from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext

from observatorio.config import PROJECT_ROOT
from observatorio.data.db import ALEMBIC_INI, Database
from observatorio.data.models import Base


def test_migrations_match_the_models(db: Database) -> None:
    """Fails if a model changed without a new Alembic revision."""
    with db.engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"render_as_batch": True})
        diff = compare_metadata(context, Base.metadata)

    assert diff == []


def test_migrations_downgrade_and_upgrade_cleanly(db: Database) -> None:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    config.attributes["configure_logger"] = False
    with db.engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
        command.upgrade(config, "head")


def test_migrate_is_idempotent(db: Database) -> None:
    db.migrate()
    db.migrate()
