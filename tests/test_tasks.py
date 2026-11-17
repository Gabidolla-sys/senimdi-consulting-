from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.config import settings
from app.models import TaskNotification
from app.services.task_reminder_service import dispatch_due_task_reminders
from app.services.task_service import task_status
from app.models import Task


def create_lead(client, name="Клиент Задач", phone="+7 700 000 00 04"):
    response = client.post("/api/leads", json={
        "full_name": name,
        "phone": phone,
        "business_type": "ИП",
        "city": "Алматы",
        "business_age": "2 года",
        "requested_amount": 3000000,
        "purpose": "Оборотные средства",
        "comments": "",
    })
    assert response.status_code == 201
    return response.json()


def task_payload(due_at, **overrides):
    data = {
        "title": "Позвонить клиенту",
        "description": "Уточнить документы",
        "due_at": due_at.isoformat(),
        "priority": "HIGH",
        "assigned_manager": "Алия",
    }
    data.update(overrides)
    return data


def test_task_creation_links_to_client_and_application(client, manager_headers):
    lead = create_lead(client)
    response = client.post("/api/tasks", headers=manager_headers, json=task_payload(
        datetime.now(timezone.utc) + timedelta(days=1), lead_id=lead["id"]
    ))
    assert response.status_code == 201
    task = response.json()
    assert task["lead_id"] == lead["id"]
    assert task["client_id"] == lead["client_id"]
    assert task["client_name"] == lead["full_name"]
    assert task["lead_name"] == lead["full_name"]
    assert task["assigned_manager"] == "Алия"
    assert task["priority"] == "HIGH"
    assert task["status"] == "NEW"
    client_detail = client.get(f"/api/clients/{lead['client_id']}", headers=manager_headers).json()
    assert client_detail["tasks"][0]["id"] == task["id"]
    assert client.get("/api/tasks/managers", headers=manager_headers).json() == ["Алия"]
    assert client.get(f"/api/tasks/{task['id']}", headers=manager_headers).json()["id"] == task["id"]
    assert client.get("/api/tasks?priority=HIGH&manager=Алия", headers=manager_headers).json()[0]["id"] == task["id"]


def test_task_status_and_manager_can_be_updated(client, manager_headers):
    task = client.post("/api/tasks", headers=manager_headers, json=task_payload(datetime.now(timezone.utc) + timedelta(days=2))).json()
    changed = client.patch(f"/api/tasks/{task['id']}", headers=manager_headers, json={
        "status": "IN_PROGRESS", "assigned_manager": "Данияр"
    })
    assert changed.status_code == 200
    assert changed.json()["status"] == "IN_PROGRESS"
    assert changed.json()["assigned_manager"] == "Данияр"
    done = client.patch(f"/api/tasks/{task['id']}", headers=manager_headers, json={"status": "COMPLETED"})
    assert done.json()["status"] == "COMPLETED"


def test_overdue_status_is_derived_automatically(client, manager_headers):
    overdue = client.post("/api/tasks", headers=manager_headers, json=task_payload(datetime.now(timezone.utc) - timedelta(minutes=2))).json()
    assert overdue["status"] == "OVERDUE"
    with client.db_session_factory() as db:
        task = db.get(Task, overdue["id"])
        assert task_status(task) == "OVERDUE"
        task.status = "COMPLETED"
        assert task_status(task) == "COMPLETED"
    stats = client.get("/api/tasks/stats", headers=manager_headers).json()
    assert stats["overdue"] == 1
    assert stats["total"] == 1


def test_task_routes_require_manager_auth(client):
    assert client.get("/api/tasks").status_code == 401
    assert client.post("/api/tasks", json=task_payload(datetime.now(timezone.utc) + timedelta(days=1))).status_code == 401


def test_reminders_send_once_and_save_each_attempt(client, manager_headers, monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "mock-bot-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "mock-chat")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    task = client.post("/api/tasks", headers=manager_headers, json=task_payload(now + timedelta(minutes=25))).json()
    deliveries = []
    monkeypatch.setattr("app.services.task_reminder_service.send_task_notification", lambda task_obj, kind: deliveries.append((task_obj.id, kind)) or True)

    first = dispatch_due_task_reminders(client.db_session_factory, now=now)
    second = dispatch_due_task_reminders(client.db_session_factory, now=now + timedelta(seconds=10))
    assert first["sent"] == 1
    assert second["sent"] == 0
    assert deliveries == [(task["id"], "BEFORE_DUE")]

    due = dispatch_due_task_reminders(client.db_session_factory, now=now + timedelta(minutes=25))
    overdue = dispatch_due_task_reminders(client.db_session_factory, now=now + timedelta(minutes=26))
    overdue_again = dispatch_due_task_reminders(client.db_session_factory, now=now + timedelta(minutes=27))
    assert due["sent"] == 1
    assert overdue["sent"] == 1
    assert overdue_again["sent"] == 0
    assert [kind for _, kind in deliveries] == ["BEFORE_DUE", "DUE", "OVERDUE"]

    with client.db_session_factory() as db:
        saved = list(db.scalars(select(TaskNotification).where(TaskNotification.task_id == task["id"])))
    assert {item.kind for item in saved} == {"BEFORE_DUE", "DUE", "OVERDUE"}
    assert all(item.delivery_status == "SENT" and item.sent_at for item in saved)


def test_failed_telegram_attempt_is_recorded_and_not_retried(client, manager_headers, monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "mock-bot-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "mock-chat")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    task = client.post("/api/tasks", headers=manager_headers, json=task_payload(now + timedelta(minutes=10))).json()
    attempts = []
    monkeypatch.setattr("app.services.task_reminder_service.send_task_notification", lambda *_: attempts.append(1) or False)
    first = dispatch_due_task_reminders(client.db_session_factory, now=now)
    again = dispatch_due_task_reminders(client.db_session_factory, now=now + timedelta(seconds=10))
    assert first["failed"] == 1
    assert again["sent"] == 0
    assert len(attempts) == 1
    with client.db_session_factory() as db:
        notification = db.scalar(select(TaskNotification).where(TaskNotification.task_id == task["id"]))
        assert notification.delivery_status == "FAILED"
        assert notification.sent_at is None


def test_custom_reminder_is_sent_once(client, manager_headers, monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "mock-bot-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "mock-chat")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    task = client.post("/api/tasks", headers=manager_headers, json=task_payload(
        now + timedelta(hours=2), remind_at=(now - timedelta(minutes=1)).isoformat()
    )).json()
    deliveries = []
    monkeypatch.setattr("app.services.task_reminder_service.send_task_notification", lambda task_obj, kind: deliveries.append(kind) or True)
    assert dispatch_due_task_reminders(client.db_session_factory, now=now)["sent"] == 1
    assert dispatch_due_task_reminders(client.db_session_factory, now=now + timedelta(seconds=10))["sent"] == 0
    assert deliveries == ["CUSTOM"]


def test_custom_reminder_at_automatic_time_is_coalesced(client, manager_headers, monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "mock-bot-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "mock-chat")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    due_at = now + timedelta(minutes=30)
    client.post("/api/tasks", headers=manager_headers, json=task_payload(
        due_at, remind_at=now.isoformat()
    ))
    deliveries = []
    monkeypatch.setattr("app.services.task_reminder_service.send_task_notification", lambda task_obj, kind: deliveries.append(kind) or True)
    assert dispatch_due_task_reminders(client.db_session_factory, now=now)["sent"] == 1
    assert deliveries == ["BEFORE_DUE"]
