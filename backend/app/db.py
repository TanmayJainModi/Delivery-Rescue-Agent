from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


def make_session_factory(url: str) -> sessionmaker:
    """Connect to the database and create any missing tables."""
    from . import models, whatsapp  # noqa: F401  (registers the tables)
    from .tms import writes  # noqa: F401

    # Hosting services give "postgres://" or "postgresql://", which would pick a driver we don't have
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    # SQLite lets one writer in at a time; the others wait their turn, by default only 5 seconds
    patience = {"timeout": 30} if url.startswith("sqlite") else {}
    engine = create_engine(url, pool_pre_ping=True, connect_args=patience)
    Base.metadata.create_all(engine)
    _add_new_columns(engine)
    return sessionmaker(engine, expire_on_commit=False)


def _add_new_columns(engine) -> None:
    """Lets a database from an older version keep working. Only handles new columns that
    may be empty, which is all we have needed."""
    inspector = inspect(engine)
    quote = engine.dialect.identifier_preparer.quote
    with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in existing:
                    kind = column.type.compile(engine.dialect)
                    connection.execute(text(
                        f"ALTER TABLE {quote(table.name)} ADD COLUMN {quote(column.name)} {kind}"))
