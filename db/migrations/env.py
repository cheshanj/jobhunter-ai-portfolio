from logging.config import fileConfig

from sqlalchemy import engine_from_config, event, pool

from alembic import context

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

from config import settings as app_settings  # noqa: E402
from db.models import Base  # noqa: E402

configured_url = config.get_main_option("sqlalchemy.url")
if not configured_url or configured_url == "driver://user:pass@localhost/dbname":
    config.set_main_option("sqlalchemy.url", app_settings.database_url)

target_metadata = Base.metadata


def _is_sqlite_url() -> bool:
    return "sqlite" in config.get_main_option("sqlalchemy.url")


def _apply_sqlite_pragmas(dbapi_conn, _record):
    """Enable WAL mode and foreign keys for every SQLite connection."""
    if _is_sqlite_url():
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (SQL output only, no DB connection)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode with a live DB connection."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    event.listen(connectable, "connect", _apply_sqlite_pragmas)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
