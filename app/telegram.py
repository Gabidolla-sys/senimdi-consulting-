"""Best-effort Telegram notifications for newly created leads."""
import html
import logging
from datetime import timezone

import httpx

from app.config import settings
from app.models import Lead, Task

logger = logging.getLogger(__name__)
TELEGRAM_TIMEOUT_SECONDS = 5.0


def format_lead_notification(lead: Lead) -> str:
    """Render a manager-friendly Telegram HTML message, escaping user input."""
    created_at = lead.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    date_text = created_at.astimezone().strftime("%d.%m.%Y %H:%M")

    def value(raw: str | int | None, fallback: str = "—") -> str:
        return html.escape(str(raw).strip() if raw is not None and str(raw).strip() else fallback)

    rows = [
        "<b>🔔 Новая заявка SENIMDI CONSULTING</b>",
        f"<b>Имя:</b> {value(lead.full_name)}",
        f"<b>Телефон:</b> {value(lead.phone)}",
        f"<b>Бизнес:</b> {value(lead.business_type)}",
        f"<b>Город:</b> {value(lead.city)}",
    ]
    if lead.requested_amount is not None and lead.requested_amount > 0:
        rows.append(f"<b>Сумма финансирования:</b> {value(f'{lead.requested_amount:,}'.replace(',', ' '))} ₸")
    if lead.purpose and lead.purpose.strip():
        rows.append(f"<b>Интересующая услуга / цель:</b> {value(lead.purpose)}")
    rows.extend([
        f"<b>Приоритет:</b> {value(lead.priority)}",
        f"<b>Создана:</b> {value(date_text)}",
        f"<b>№ заявки:</b> {value(lead.id)}",
    ])
    return "\n".join(rows)


def send_telegram_notification(lead: Lead) -> bool:
    """Send one Telegram message. Failures are logged without exposing secrets."""
    token = settings.telegram_bot_token
    chat_id = settings.telegram_chat_id
    if not token or not chat_id:
        missing = []
        if not token:
            missing.append("TELEGRAM_BOT_TOKEN")
        if not chat_id:
            missing.append("TELEGRAM_CHAT_ID")
        logger.warning("Telegram notification skipped: missing configuration for %s", ", ".join(missing))
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": format_lead_notification(lead),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        response = httpx.post(url, json=payload, timeout=TELEGRAM_TIMEOUT_SECONDS)
    except httpx.TimeoutException:
        logger.error("Telegram request timed out lead_id=%s timeout_seconds=%s", lead.id, TELEGRAM_TIMEOUT_SECONDS)
        return False
    except httpx.HTTPError as exc:
        logger.error("Telegram transport error=%s lead_id=%s", type(exc).__name__, lead.id)
        return False
    except Exception as exc:
        # Do not log exception text or traceback: request URLs contain the bot token.
        logger.error("Telegram request failed error=%s lead_id=%s", type(exc).__name__, lead.id)
        return False

    if response.status_code >= 400:
        if response.status_code == 401:
            reason = "authentication_rejected"
        elif response.status_code == 403:
            reason = "forbidden"
        elif response.status_code == 429:
            reason = "rate_limited"
        elif response.status_code >= 500:
            reason = "telegram_server_error"
        else:
            reason = "request_rejected"
        logger.warning("Telegram HTTP error status=%s reason=%s lead_id=%s", response.status_code, reason, lead.id)
        return False

    try:
        body = response.json()
    except (ValueError, TypeError):
        logger.warning("Telegram returned invalid JSON lead_id=%s", lead.id)
        return False
    if not isinstance(body, dict) or body.get("ok") is not True:
        error_code = body.get("error_code") if isinstance(body, dict) else None
        if not isinstance(error_code, int):
            error_code = "unknown"
        description = str(body.get("description", "")).casefold() if isinstance(body, dict) else ""
        if "chat not found" in description:
            reason = "chat_not_found"
        elif "blocked" in description:
            reason = "bot_blocked_or_forbidden"
        else:
            reason = "api_rejected"
        logger.warning("Telegram API rejected notification error_code=%s reason=%s lead_id=%s", error_code, reason, lead.id)
        return False

    logger.info("Telegram API accepted notification lead_id=%s", lead.id)
    return True


def send_task_notification(task: Task, kind: str) -> bool:
    """Send a one-off task reminder using the configured manager bot chat."""
    token = settings.telegram_bot_token
    chat_id = settings.telegram_chat_id
    if not token or not chat_id:
        return False
    labels = {
        "CUSTOM": "⏰ Напоминание по задаче",
        "BEFORE_DUE": "🔔 До срока задачи осталось 30 минут",
        "DUE": "⌛ Наступил срок задачи",
        "OVERDUE": "⚠️ Задача просрочена",
    }
    due_at = task.due_at
    if due_at.tzinfo is None:
        due_at = due_at.replace(tzinfo=timezone.utc)
    due_text = due_at.astimezone().strftime("%d.%m.%Y %H:%M")
    safe = lambda value: html.escape(str(value).strip()) if value else "—"
    priority_labels = {"LOW": "Низкий", "MEDIUM": "Средний", "HIGH": "Высокий"}
    body = [
        f"<b>{labels.get(kind, '🔔 Напоминание по задаче')}</b>",
        f"<b>Задача #{task.id}:</b> {safe(task.title)}",
        f"<b>Срок:</b> {safe(due_text)}",
        f"<b>Приоритет:</b> {safe(priority_labels.get(task.priority, task.priority))}",
        f"<b>Ответственный:</b> {safe(task.assigned_manager)}",
    ]
    if task.client:
        body.append(f"<b>Клиент:</b> {safe(task.client.full_name)}")
        if task.client.phone:
            body.append(f"<b>Телефон:</b> {safe(task.client.phone)}")
    if task.lead_id:
        body.append(f"<b>Заявка:</b> #{task.lead_id}")
    if task.description:
        body.append(f"<b>Описание:</b> {safe(task.description[:500])}")
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": "\n".join(body), "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=TELEGRAM_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        if not response.json().get("ok"):
            raise RuntimeError("Telegram API rejected the notification")
        return True
    except Exception as exc:
        logger.warning("Task Telegram notification failed (%s)", type(exc).__name__)
        return False
