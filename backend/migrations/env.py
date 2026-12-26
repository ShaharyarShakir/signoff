"""Alembic runs this file for every command."""

import logging

from alembic import context

from app.db import admin_engine
from app.models import Base

# Show which migrations run.
logging.basicConfig()
logging.getLogger("alembic").setLevel(logging.INFO)


def include_name(name, type_, parent_names) -> bool:
    # LlamaIndex and LangGraph own the other tables. Without this filter,
    # Alembic would write migrations that drop them.
    return type_ != "table" or name in Base.metadata.tables


if context.is_offline_mode():  # --sql: print the SQL without a database
    context.configure(
        dialect_name="postgresql", target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    with admin_engine().connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            include_name=include_name,
        )
        with context.begin_transaction():
            context.run_migrations()
