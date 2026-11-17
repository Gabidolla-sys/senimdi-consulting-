from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.engine import make_url

from app.config import settings

def _prepare_sqlite_parent(database_url: str) -> None:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return
    database_file = Path(url.database).expanduser()
    database_file.parent.mkdir(parents=True, exist_ok=True)


_prepare_sqlite_parent(settings.database_url)
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def initialize_database(bind=engine) -> None:
    """Create missing tables and apply additive SQLite-compatible upgrades."""
    Base.metadata.create_all(bind=bind)
    inspector = inspect(bind)
    if "leads" in inspector.get_table_names():
        columns = {column["name"] for column in inspector.get_columns("leads")}
        if "telegram_notified" not in columns:
            with bind.begin() as connection:
                connection.execute(text("ALTER TABLE leads ADD COLUMN telegram_notified BOOLEAN NOT NULL DEFAULT 0"))
            columns.add("telegram_notified")
        if "assigned_manager" not in columns:
            with bind.begin() as connection:
                connection.execute(text("ALTER TABLE leads ADD COLUMN assigned_manager VARCHAR(160)"))
            columns.add("assigned_manager")
        if "client_id" not in columns:
            with bind.begin() as connection:
                connection.execute(text("ALTER TABLE leads ADD COLUMN client_id INTEGER REFERENCES clients(id)"))
        with bind.begin() as connection:
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_client_id ON leads (client_id)"))
    # Import after create_all so all ORM tables are registered before migration.
    from app.services.client_service import backfill_clients

    session = sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)()
    try:
        backfill_clients(session)
    finally:
        session.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
