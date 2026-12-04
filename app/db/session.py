from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_database_url

database_url = get_database_url()
engine_options = (
    {"connect_args": {"check_same_thread": False}} if database_url.startswith("sqlite") else {}
)
engine = create_engine(database_url, **engine_options)
if database_url.startswith("sqlite"):
    event.listen(
        engine,
        "connect",
        lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
    )
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session
