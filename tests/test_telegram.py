from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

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


def test_notification_omits_amount_when_not_provided():
    message = format_lead_notification(sample_lead(requested_amount=None, purpose=""))
    assert "Сумма финансирования" not in message
    assert "Интересующая услуга / цель" not in message


def test_successful_send_uses_html_timeout_and_safe_log(monkeypatch, caplog):
    caplog.set_level("INFO", logger="app.telegram")
    monkeypatch.setattr(settings, "telegram_bot_token", "test-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "12345")
    calls = []

    class Response:
        status_code = 200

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
    assert "Telegram API accepted notification" in caplog.text
    assert "test-token" not in caplog.text
    assert "+7 700" not in caplog.text
    assert "Айгерим" not in caplog.text


def test_telegram_not_configured_skips_request(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    monkeypatch.setattr(settings, "telegram_chat_id", "")
    assert send_telegram_notification(sample_lead()) is False


@pytest.mark.parametrize(("token", "chat_id", "missing_name"), [
    ("", "", "TELEGRAM_BOT_TOKEN"),
    ("mock-token", "", "TELEGRAM_CHAT_ID"),
    ("", "mock-chat", "TELEGRAM_BOT_TOKEN"),
])
def test_missing_telegram_configuration_is_logged_without_values(monkeypatch, caplog, token, chat_id, missing_name):
    monkeypatch.setattr(settings, "telegram_bot_token", token)
    monkeypatch.setattr(settings, "telegram_chat_id", chat_id)
    monkeypatch.setattr("app.telegram.httpx.post", lambda *args, **kwargs: pytest.fail("Telegram must not be called"))
    assert send_telegram_notification(sample_lead()) is False
    assert missing_name in caplog.text
    if token:
        assert token not in caplog.text
    if chat_id:
        assert chat_id not in caplog.text


def test_telegram_timeout_is_logged_without_request_url_or_personal_data(monkeypatch, caplog):
    secret_token = "mock-secret-token-must-not-be-logged"
    monkeypatch.setattr(settings, "telegram_bot_token", secret_token)
    monkeypatch.setattr(settings, "telegram_chat_id", "mock-private-chat")

    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout(f"timed out requesting bot{secret_token}/sendMessage")

    monkeypatch.setattr("app.telegram.httpx.post", timeout)
    assert send_telegram_notification(sample_lead()) is False
    assert "timed out" in caplog.text
    assert secret_token not in caplog.text
    assert "Айгерим" not in caplog.text
    assert "+7 700" not in caplog.text


def test_telegram_api_error_is_reported_as_failed_send_without_personal_data(monkeypatch, caplog):
    monkeypatch.setattr(settings, "telegram_bot_token", "test-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "12345")

    class Response:
        status_code = 200

        def json(self):
            return {"ok": False, "description": "chat not found"}

    monkeypatch.setattr("app.telegram.httpx.post", lambda *args, **kwargs: Response())
    assert send_telegram_notification(sample_lead()) is False
    assert "chat_not_found" in caplog.text
    assert "test-token" not in caplog.text
    assert "Айгерим" not in caplog.text


def test_telegram_http_error_logs_status_without_token(monkeypatch, caplog):
    secret_token = "mock-http-token-must-not-be-logged"
    monkeypatch.setattr(settings, "telegram_bot_token", secret_token)
    monkeypatch.setattr(settings, "telegram_chat_id", "mock-chat")

    class Response:
        status_code = 401

    monkeypatch.setattr("app.telegram.httpx.post", lambda *args, **kwargs: Response())
    assert send_telegram_notification(sample_lead()) is False
    assert "status=401" in caplog.text
    assert "authentication_rejected" in caplog.text
    assert secret_token not in caplog.text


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
    assert len(client.get("/api/leads", headers={"X-Manager-Password": "test-secret"}).json()) == 1


def test_repeat_submission_returns_existing_lead_without_duplicate_telegram(client, monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "mock-token")
    monkeypatch.setattr(settings, "telegram_chat_id", "mock-chat")
    attempts = []
    monkeypatch.setattr("app.services.lead_service.send_telegram_notification", lambda lead: attempts.append(lead.id) or True)
    payload = {
        "full_name": "Демо Клиент Повтор",
        "phone": "+7 700 000 00 04",
        "business_type": "ИП",
        "city": "Алматы",
        "business_age": "2 года",
        "requested_amount": 5_000_000,
        "purpose": "Закупка оборудования",
        "comments": "Перезвонить",
    }
    first = client.post("/api/leads", json=payload)
    second = client.post("/api/leads", json=payload)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert attempts == [first.json()["id"]]
    assert len(client.get("/api/leads", headers={"X-Manager-Password": "test-secret"}).json()) == 1


def test_phone_rate_limit_returns_readable_429(client):
    base = {
        "full_name": "Демо Клиент Лимит",
        "phone": "+7 700 000 00 06",
        "business_type": "ИП",
        "city": "Алматы",
        "business_age": "2 года",
        "requested_amount": 5_000_000,
        "comments": "",
    }
    for purpose in ("Оборотные средства", "Оборудование", "Закупки"):
        response = client.post("/api/leads", json={**base, "purpose": purpose})
        assert response.status_code == 201
    limited = client.post("/api/leads", json={**base, "purpose": "Другой запрос"})
    assert limited.status_code == 429
    assert "слишком много заявок" in limited.json()["detail"].casefold()
    assert int(limited.headers["Retry-After"]) > 0
    assert len(client.get("/api/leads", headers={"X-Manager-Password": "test-secret"}).json()) == 3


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
