"""Explicitly populate an isolated SQLite file with fictional demo records."""
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import ROOT_DIR, settings
from app.database import initialize_database
from app.models import Client, ConversationMessage, Lead, LeadNote, Task
from app.services.client_service import normalize_phone

DEMO_MARKER = "SENIMDI_DEMO_SEED_V1"


def _database_file(database_path: str | Path) -> Path:
    path = Path(database_path).expanduser().resolve()
    production_paths = {
        (ROOT_DIR / "data" / "senimdi.db").resolve(),
        Path("/var/data/senimdi.db").resolve(),
    }
    configured = make_url(settings.database_url)
    if configured.get_backend_name() == "sqlite" and configured.database not in (None, ":memory:"):
        production_paths.add(Path(configured.database).expanduser().resolve())
    if path in production_paths:
        raise ValueError("Refusing to seed a configured or known production database")
    if path.name.casefold() != "senimdi-demo.db":
        raise ValueError("Demo database filename must be senimdi-demo.db")
    return path


def seed_demo_database(database_path: str | Path) -> dict[str, int | bool]:
    """Create fictional records once; refuse non-demo databases with data."""
    path = _database_file(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    try:
        if path.exists() and path.stat().st_size:
            with engine.connect() as connection:
                table_names = set(inspect(engine).get_table_names())
                if table_names:
                    if "leads" not in table_names:
                        raise ValueError("Refusing to seed an existing database without demo records")
                    total = connection.exec_driver_sql("SELECT count(*) FROM leads").scalar_one()
                    seeded = connection.exec_driver_sql(
                        "SELECT count(*) FROM leads WHERE conversation_summary = ?", (DEMO_MARKER,)
                    ).scalar_one()
                    if total and total != seeded:
                        raise ValueError("Refusing to seed a database containing non-demo applications")

        initialize_database(bind=engine)
        with Session(engine, expire_on_commit=False) as db:
            existing = db.scalar(select(func.count()).select_from(Lead).where(Lead.conversation_summary == DEMO_MARKER))
            if existing:
                clients = db.scalar(select(func.count()).select_from(Client)) or 0
                tasks = db.scalar(select(func.count()).select_from(Task)) or 0
                return {"created": False, "clients": clients, "leads": existing, "tasks": tasks}

            now = datetime.now(timezone.utc).replace(microsecond=0)
            samples = [
                {"name": "Демо-клиент Алия Садыкова", "phone": "+7 700 000 00 01", "city": "Алматы", "business": "ИП", "amount": 5_000_000, "purpose": "Оборотные средства"},
                {"name": "Демо-клиент Тимур Нуров", "phone": "+7 700 000 00 02", "city": "Астана", "business": "ТОО", "amount": 12_000_000, "purpose": "Закупка оборудования"},
                {"name": "Демо-клиент Аружан Ермекова", "phone": "+7 700 000 00 03", "city": "Шымкент", "business": "ИП", "amount": 2_500_000, "purpose": "Пополнение оборотных средств"},
            ]
            for index, sample in enumerate(samples):
                created_at = now - timedelta(days=6 - index * 2)
                client = Client(
                    full_name=sample["name"], phone=sample["phone"],
                    normalized_phone=normalize_phone(sample["phone"]), city=sample["city"],
                    business_type=sample["business"], first_contact_at=created_at,
                    last_contact_at=created_at, request_count=1,
                )
                db.add(client)
                db.flush()
                lead = Lead(
                    full_name=sample["name"], phone=sample["phone"],
                    business_type=sample["business"], city=sample["city"],
                    business_age="Более 2 лет", requested_amount=sample["amount"],
                    purpose=sample["purpose"], comments="Демонстрационная запись, вымышленные данные.",
                    status=("NEW", "IN_PROGRESS", "COMPLETED")[index],
                    priority=("MEDIUM_PRIORITY", "HIGH_PRIORITY", "NEEDS_REVIEW")[index],
                    conversation_summary=DEMO_MARKER, client_id=client.id,
                    assigned_manager="Демо-менеджер", created_at=created_at,
                )
                db.add(lead)
                db.flush()
                db.add_all([
                    ConversationMessage(lead_id=lead.id, role="user", content="Здравствуйте, расскажите о возможностях финансирования.", created_at=created_at),
                    ConversationMessage(lead_id=lead.id, role="assistant", content="Здравствуйте! Условия уточняет менеджер. Могу помочь оформить заявку.", created_at=created_at + timedelta(minutes=1)),
                    ConversationMessage(lead_id=lead.id, role="user", content="Хочу оставить заявку.", created_at=created_at + timedelta(minutes=2)),
                    LeadNote(lead_id=lead.id, author="Демо-менеджер", content="Демонстрационная внутренняя заметка.", created_at=created_at + timedelta(minutes=3)),
                ])
                db.add(Task(
                    title=("Связаться с клиентом", "Уточнить документы", "Демо-задача выполнена")[index],
                    description="Демонстрационная задача с вымышленными данными.",
                    client_id=client.id, lead_id=lead.id, assigned_manager="Демо-менеджер",
                    created_at=created_at, due_at=now + timedelta(days=index + 1),
                    priority=("MEDIUM", "HIGH", "LOW")[index],
                    status=("NEW", "IN_PROGRESS", "COMPLETED")[index],
                ))
            db.commit()
            return {"created": True, "clients": len(samples), "leads": len(samples), "tasks": len(samples)}
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed a separate SQLite file with fictional SENIMDI demo data.")
    parser.add_argument("--database-path", required=True, help="Use a dedicated file named senimdi-demo.db")
    args = parser.parse_args()
    result = seed_demo_database(args.database_path)
    if result["created"]:
        print(f"Demo records created: {result['clients']} clients, {result['leads']} leads, {result['tasks']} tasks.")
    else:
        print(f"Demo records already exist: {result['clients']} clients, {result['leads']} leads, {result['tasks']} tasks.")


if __name__ == "__main__":
    main()
