#Themba Shongwe 
#SHNTHE021

"""
alembic/env.py
 
Configured for ADMIT. Two deliberate changes from Alembic's generated default:
 
1. target_metadata points at our Base.metadata, so `alembic revision
   --autogenerate` can diff the real models.py against the live database.
   Importing app.models is what registers every table on that metadata —
   without that import, autogenerate would see an empty schema and try to
   DROP all your tables.
 
2. The database URL is read from the environment (.env), NOT from
   alembic.ini. The URL contains the Supabase password, and alembic.ini is
   committed to git — hardcoding it there would leak the credential.
"""
 
import os
import sys
from logging.config import fileConfig
 
from sqlalchemy import engine_from_config, pool
from dotenv import load_dotenv
from alembic import context
 
# Make the project root importable so `app.*` resolves when Alembic runs.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
 
load_dotenv()
 
from app.database import Base
# This import looks unused, but it is NOT. Importing models.py is what
# attaches every table definition to Base.metadata. Remove it and
# autogenerate will think the schema is empty.
from app import models  # noqa: F401
 
config = context.config
 
# Inject the real URL from the environment, overriding whatever placeholder
# is sitting in alembic.ini.
database_url = os.getenv("DATABASE_URL")
if not database_url:
    raise RuntimeError(
        "DATABASE_URL is not set. Alembic reads it from .env — check that the "
        "file exists and contains a DATABASE_URL line."
    )
config.set_main_option("sqlalchemy.url", database_url)
 
if config.config_file_name is not None:
    fileConfig(config.config_file_name)
 
target_metadata = Base.metadata
 
 
def run_migrations_offline() -> None:
    """Generate SQL to a file instead of running it against a live DB."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
 
 
def run_migrations_online() -> None:
    """Connect to the database and apply migrations directly."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # Without this, Alembic ignores column TYPE changes (e.g. String -> Text)
            # and you'd get silently incomplete migrations.
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
 
 
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
 























































