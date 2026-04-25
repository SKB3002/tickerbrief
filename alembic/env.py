"""Alembic environment configuration for the Equity Research Agent service.

Responsibilities:
  1. Inject the async database URL from application settings.
  2. Support offline (SQL-script) mode for review/audit without a live DB.
  3. Support online (async) mode for actual migration execution via asyncpg.
  4. Expose target_metadata so Alembic autogenerate can diff models.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import settings

# ---------------------------------------------------------------------------
# Alembic Config object — exposes values from alembic.ini
# ---------------------------------------------------------------------------
config = context.config

# Override the sqlalchemy.url placeholder with the real async URL from settings
config.set_main_option("sqlalchemy.url", settings.get_async_database_url())

# Wire Python logging to the ini-file configuration
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata for autogenerate support.
# Import ORM Base here once SQLAlchemy models are introduced.
target_metadata = None


# ---------------------------------------------------------------------------
# Offline mode — emits SQL to stdout instead of connecting to the database
# ---------------------------------------------------------------------------
def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Generates a SQL script that can be reviewed or applied manually.
    No live database connection is required.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


# ---------------------------------------------------------------------------
# Online mode — connects to the database and executes migrations directly
# ---------------------------------------------------------------------------
def do_run_migrations(connection: Connection) -> None:
    """Execute migrations within an active synchronous connection context."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async engine and run migrations in an async context.

    Uses NullPool to avoid connection pool overhead for one-off migration runs.
    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Entry point for online migration mode — runs the async event loop."""
    asyncio.run(run_async_migrations())


# ---------------------------------------------------------------------------
# Dispatch based on execution context
# ---------------------------------------------------------------------------
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
