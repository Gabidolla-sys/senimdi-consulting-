from datetime import datetime, timezone
from types import SimpleNamespace

from app.config import settings
from app.telegram import format_lead_notification, send_task_notification, send_telegram_notification


def sample_lead(**overrides):
    values = {
        "id": 42,
        "full_name": "Айгерим <Тест>",
        "phone": "+7 700 000 00 01",
        "business_type": "ИП",
        "requested_amount": 5_000_000,
        "city": "Алматы",
        "purpose": "Оборотные средства & закупки",
        "priority": "MEDIUM_PRIORITY",
        "created_at": datetime(2026, 11, 17, 8, 30, tzinfo=timezone.utc),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_notification_message_has_required_content_and_html_escaping():
    message = format_lead_notification(sample_lead())
    assert "Айгерим &lt;Тест&gt;" in message
    assert "+7 700 000 00 01" in message
    assert "ИП" in message
    assert "5 000 000 ₸" in message
    assert "Алматы" in message
    assert "Оборотные средства &amp; закупки" in message
    assert "MEDIUM_PRIORITY" in message
    assert "17.11.2026" in message
    assert "№ заявки" in message


def test_successful_send_uses_html_and_timeout(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "test-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "12345")
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"ok": True, "result": {}}

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr("app.telegram.httpx.post", fake_post)
    assert send_telegram_notification(sample_lead()) is True
    url, kwargs = calls[0]
    assert url == "https://api.telegram.org/bottest-token/sendMessage"
    assert kwargs["json"]["parse_mode"] == "HTML"
    assert kwargs["json"]["chat_id"] == "12345"
    assert kwargs["timeout"] > 0
    assert "Айгерим &lt;Тест&gt;" in kwargs["json"]["text"]


def test_telegram_not_configured_skips_request(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "telegram_chat_id", "")
    assert send_telegram_notification(sample_lead()) is False


def test_telegram_api_error_is_reported_as_failed_send(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "test-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "12345")

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"ok": False, "description": "chat not found"}

    monkeypatch.setattr("app.telegram.httpx.post", lambda *args, **kwargs: Response())
    assert send_telegram_notification(sample_lead()) is False


def test_telegram_failure_does_not_prevent_lead_persistence(client, monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "test-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "12345")

    def fail_send(_lead):
        raise RuntimeError("simulated Telegram outage")

    monkeypatch.setattr("app.services.lead_service.send_telegram_notification", fail_send)
    response = client.post("/api/leads", json={
        "full_name": "Айгерим Тест",
        "phone": "+7 700 000 00 01",
        "business_type": "ИП",
        "city": "Алматы",
        "business_age": "2 года",
        "requested_amount": 5000000,
        "purpose": "Закупка оборудования",
        "comments": "",
    })
    assert response.status_code == 201
    assert response.json()["id"] > 0


def test_task_telegram_message_uses_mock_api_and_escapes_user_text(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "mock-task-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "12345")
    task = SimpleNamespace(
        id=7,
        title="Позвонить <клиенту>",
        due_at=datetime(2026, 11, 17, 8, 30, tzinfo=timezone.utc),
        priority="HIGH",
        assigned_manager="Алия",
        client=SimpleNamespace(full_name="Имя & Фамилия", phone="+7 700 000 00 05"),
        lead_id=13,
        description="Уточнить документы",
    )
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"ok": True}

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr("app.telegram.httpx.post", fake_post)
    assert send_task_notification(task, "BEFORE_DUE") is True
    url, request = calls[0]
    assert url.endswith("/sendMessage")
    assert request["json"]["parse_mode"] == "HTML"
    assert "&lt;клиенту&gt;" in request["json"]["text"]
    assert "Имя &amp; Фамилия" in request["json"]["text"]
    assert "30 минут" in request["json"]["text"]
    assert request["timeout"] > 0
