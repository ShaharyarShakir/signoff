from functools import lru_cache

from sqlalchemy import Engine, create_engine, make_url

from app.config import database_url


@lru_cache
def engine() -> Engine:
    url = make_url(database_url()).set(drivername="postgresql+psycopg")
    # Neon closes idle connections, so test each one before using it.
    return create_engine(url, pool_pre_ping=True)
