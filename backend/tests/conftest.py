import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app import retrieval, tracing
from app.db import admin_engine, engine

ALEMBIC = Config(Path(__file__).parent.parent / "alembic.ini")


@pytest.fixture(autouse=True)
def no_tracing(monkeypatch):
    """Tests must not send traces, even with the keys of a .env."""
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    tracing.tracers.cache_clear()


@pytest.fixture(scope="session")
def postgres_url():
    """A temporary Postgres, so tests never touch the database in .env.

    The dev shell provides initdb and pg_ctl.
    """
    with TemporaryDirectory(prefix="signoff-pg-") as folder:
        data = f"{folder}/data"
        subprocess.run(
            ["initdb", "-D", data, "-U", "postgres", "-A", "trust", "--no-sync"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        # Listen on a socket file in the folder only, not on a network port.
        options = f"-c listen_addresses='' -c unix_socket_directories={folder}"
        subprocess.run(
            ["pg_ctl", "-D", data, "-l", f"{folder}/log", "-o", options, "-w", "start"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        try:
            yield f"postgresql://postgres@/postgres?host={folder}"
        finally:
            subprocess.run(
                ["pg_ctl", "-D", data, "-m", "immediate", "stop"],
                check=True,
                stdout=subprocess.DEVNULL,
            )


@pytest.fixture
def database(postgres_url, monkeypatch):
    """The migrated temporary database, without orders. Yields the admin's engine.

    The app itself connects as its limited role, as on Render.
    """
    monkeypatch.setenv("ADMIN_DATABASE_URL", postgres_url)
    monkeypatch.setenv("DATABASE_URL", postgres_url.replace("postgres@", "signoff_app@"))
    forget_engines()  # they may hold a connection to another database
    command.upgrade(ALEMBIC, "head")
    with admin_engine().begin() as connection:
        connection.execute(text("ALTER ROLE signoff_app LOGIN"))
    yield admin_engine()
    engine().dispose()
    command.downgrade(ALEMBIC, "base")
    admin_engine().dispose()
    forget_engines()


def forget_engines() -> None:
    engine.cache_clear()
    admin_engine.cache_clear()
    retrieval.vector_store.cache_clear()
