"""Polling dispatcher for durable, at-most-once task reminders."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import Task, TaskNotification
from app.services.task_service import as_utc
from app.telegram import send_task_notification

logger = logging.getLogger(__name__)
REMINDER_LEAD_TIME = timedelta(minutes=30)


def _schedule_key(value: datetime) -> str:
    return as_utc(value).isoformat(timespec="seconds")


def _notification_exists(db: Session, task_id: int, kind: str, key: str) -> bool:
    return db.scalar(select(TaskNotification.id).where(
        TaskNotification.task_id == task_id,
        TaskNotification.kind == kind,
        TaskNotification.schedule_key == key,
    )) is not None


def _claim_and_send(db: Session, task: Task, kind: str, key: str, now: datetime) -> str | None:
    if _notification_exists(db, task.id, kind, key):
        return None
    record = TaskNotification(
        task_id=task.id,
        kind=kind,
        schedule_key=key,
        attempted_at=now,
        delivery_status="SENDING",
    )
    db.add(record)
    try:
        db.commit()  # unique event is claimed before the network call
    except IntegrityError:
        db.rollback()
        return None
    db.refresh(record)

    try:
        sent = send_task_notification(task, kind)
    except Exception as exc:
        logger.warning("Task notification failed (%s)", type(exc).__name__)
        sent = False
    record.delivery_status = "SENT" if sent else "FAILED"
    record.sent_at = now if sent else None
    db.commit()
    return record.delivery_status


def dispatch_due_task_reminders(session_factory=SessionLocal, now: datetime | None = None) -> dict[str, int]:
    """Attempt each due reminder once and persist both success and failure."""
    results = {"sent": 0, "failed": 0, "skipped": 0}
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return results

    now = as_utc(now or datetime.now(timezone.utc))
    with session_factory() as db:
        tasks = list(db.scalars(select(Task).where(Task.status != "COMPLETED")))
        for task in tasks:
            due_at = as_utc(task.due_at)
            due_key = _schedule_key(due_at)
            events: list[tuple[str, str]] = []
            custom_time = as_utc(task.remind_at) if task.remind_at else None
            automatic_before_time = due_at - REMINDER_LEAD_TIME
            if custom_time and custom_time <= now and custom_time not in {due_at, automatic_before_time}:
                events.append(("CUSTOM", _schedule_key(task.remind_at)))
            if now < due_at <= now + REMINDER_LEAD_TIME and custom_time != due_at:
                events.append(("BEFORE_DUE", due_key))

            due_attempted_this_cycle = False
            if now >= due_at and not _notification_exists(db, task.id, "DUE", due_key):
                events.append(("DUE", due_key))
                due_attempted_this_cycle = True
            elif now > due_at and not _notification_exists(db, task.id, "OVERDUE", due_key):
                # Let the exact-deadline reminder go first; overdue is picked
                # up on the following polling pass.
                events.append(("OVERDUE", due_key))

            for kind, key in events:
                outcome = _claim_and_send(db, task, kind, key, now)
                if outcome is None:
                    results["skipped"] += 1
                elif outcome == "SENT":
                    results["sent"] += 1
                else:
                    results["failed"] += 1

            # The flag documents intentionally deferred overdue handling and
            # avoids sending two deadline notifications in the same poll.
            if due_attempted_this_cycle:
                logger.debug("Overdue reminder deferred for task id %s", task.id)
    return results
