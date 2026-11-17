from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app.database import initialize_database
from app.services.client_service import normalize_phone


def lead_payload(full_name="Айгерим Тест", phone="+7 700 000 00 01", city="Алматы"):
    return {
        "full_name": full_name,
        "phone": phone,
        "business_type": "ИП",
        "city": city,
        "business_age": "2 года",
        "requested_amount": 5_000_000,
        "purpose": "Оборотные средства",
        "comments": "",
    }


def test_phone_normalization_handles_kazakhstan_formats():
    assert normalize_phone("+7 (700) 000-00-01") == "77000000001"
    assert normalize_phone("8 700 000 00 01") == "77000000001"
    assert normalize_phone("7000000001") == "77000000001"
    assert normalize_phone("12345") is None
    assert normalize_phone("") is None


def test_new_lead_creates_client_and_repeated_phone_links_same_client(client, manager_headers):
    first = client.post("/api/leads", json=lead_payload()).json()
    second = client.post("/api/leads", json=lead_payload(phone="8 700 000 00 01", city="Астана")).json()
    assert first["client_id"] == second["client_id"]

    clients = client.get("/api/clients", headers=manager_headers)
    assert clients.status_code == 200
    assert len(clients.json()) == 1
    customer = clients.json()[0]
    assert customer["request_count"] == 2
    assert customer["city"] == "Астана"
    assert customer["first_contact_at"] <= customer["last_contact_at"]

    detail = client.get(f"/api/clients/{customer['id']}", headers=manager_headers)
    assert detail.status_code == 200
    assert len(detail.json()["leads"]) == 2
    assert {item["id"] for item in detail.json()["leads"]} == {first["id"], second["id"]}
    assert len(client.get("/api/clients?search=Айгерим", headers=manager_headers).json()) == 1
    assert len(client.get("/api/clients?search=77000000001", headers=manager_headers).json()) == 1


def test_same_phone_with_conflicting_names_is_not_merged(client, manager_headers):
    first = client.post("/api/leads", json=lead_payload(full_name="Айгерим Тест")).json()
    second = client.post("/api/leads", json=lead_payload(full_name="Данияр Другой")).json()
    assert first["client_id"] != second["client_id"]
    assert len(client.get("/api/clients", headers=manager_headers).json()) == 2


def test_client_routes_require_manager_auth(client):
    assert client.get("/api/clients").status_code == 401
    assert client.get("/api/clients/1").status_code == 401


def test_main_pages_and_crm_scripts_are_served(client):
    home = client.get("/")
    assert home.status_code == 200
    assert "Нажимая кнопку отправки" in home.text
    assert "Не указывайте данные банковских карт, пароли и коды подтверждения" in home.text
    assert client.get("/dashboard").status_code == 200
    assert client.get("/static/js/dashboard.js").status_code == 200


def test_legacy_migration_preserves_leads_and_is_idempotent():
    migration_engine = create_engine("sqlite://")
    with migration_engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE leads (
                id INTEGER PRIMARY KEY,
                full_name VARCHAR(160) NOT NULL,
                phone VARCHAR(40) NOT NULL,
                business_type VARCHAR(30) NOT NULL,
                city VARCHAR(100) NOT NULL,
                business_age VARCHAR(100) NOT NULL,
                requested_amount INTEGER NOT NULL,
                purpose VARCHAR(500) NOT NULL,
                comments TEXT NOT NULL DEFAULT '',
                status VARCHAR(30) NOT NULL DEFAULT 'NEW',
                priority VARCHAR(30) NOT NULL DEFAULT 'NEEDS_REVIEW',
                conversation_summary TEXT NOT NULL DEFAULT '',
                created_at DATETIME NOT NULL
            )
        """))
        connection.execute(text("CREATE TABLE lead_notes (id INTEGER PRIMARY KEY, lead_id INTEGER NOT NULL, author VARCHAR(160) NOT NULL, content TEXT NOT NULL, created_at DATETIME NOT NULL)"))
        connection.execute(text("CREATE TABLE conversation_messages (id INTEGER PRIMARY KEY, lead_id INTEGER NOT NULL, role VARCHAR(20) NOT NULL, content TEXT NOT NULL, created_at DATETIME NOT NULL)"))
        connection.execute(text("""
            INSERT INTO leads (id, full_name, phone, business_type, city, business_age,
                requested_amount, purpose, comments, status, priority, conversation_summary, created_at)
            VALUES
                (51, 'Старый Клиент', '+7 700 000 00 02', 'ИП', 'Алматы', '3 года', 3000000,
                 'Оборотные средства', 'Сохранить комментарий', 'IN_PROGRESS', 'MEDIUM_PRIORITY', 'Старая переписка', '2025-01-02 10:00:00'),
                (52, 'Старый Клиент', '8 700 000 00 02', 'ИП', 'Алматы', '3 года', 4500000,
                 'Оборудование', '', 'NEW', 'MEDIUM_PRIORITY', '', '2025-03-04 11:00:00'),
                (53, 'Номер неясен', '1234567', 'ИП', 'Кокшетау', '1 год', 1000000,
                 'Закупки', '', 'NEW', 'NEEDS_REVIEW', '', '2025-04-01 11:00:00'),
                (54, 'Номер неясен', '1234567', 'ИП', 'Кокшетау', '1 год', 1000000,
                 'Закупки', '', 'NEW', 'NEEDS_REVIEW', '', '2025-04-02 11:00:00')
        """))
        connection.execute(text("INSERT INTO lead_notes VALUES (8, 51, 'Менеджер', 'Оставить старую заметку', '2025-01-02 12:00:00')"))
        connection.execute(text("INSERT INTO conversation_messages VALUES (9, 51, 'user', 'Старый текст переписки', '2025-01-02 09:00:00')"))

    try:
        initialize_database(bind=migration_engine)
        initialize_database(bind=migration_engine)
        inspector = inspect(migration_engine)
        assert "clients" in inspector.get_table_names()
        assert "tasks" in inspector.get_table_names()
        assert "task_notifications" in inspector.get_table_names()
        assert "client_id" in {column["name"] for column in inspector.get_columns("leads")}
        with Session(migration_engine) as session:
            saved = session.execute(text("SELECT id, full_name, purpose, comments, client_id FROM leads ORDER BY id")).all()
            clients = session.execute(text("SELECT id, request_count FROM clients")).all()
            old_note = session.execute(text("SELECT content FROM lead_notes WHERE id=8")).scalar_one()
            old_message = session.execute(text("SELECT content FROM conversation_messages WHERE id=9")).scalar_one()
        assert len(saved) == 4
        assert saved[0][0:4] == (51, "Старый Клиент", "Оборотные средства", "Сохранить комментарий")
        assert saved[0][4] == saved[1][4]
        assert saved[2][4] != saved[3][4]
        assert len(clients) == 3
        assert sorted(request_count for _, request_count in clients) == [1, 1, 2]
        assert old_note == "Оставить старую заметку"
        assert old_message == "Старый текст переписки"
    finally:
        migration_engine.dispose()
