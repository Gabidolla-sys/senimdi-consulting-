"""Task CRUD helpers and deadline status rules."""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Client, Lead, Task
from app.schemas import TaskCreate


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def task_status(task: Task, now: datetime | None = None) -> str:
    if task.status == "COMPLETED":
        return "COMPLETED"
    return "OVERDUE" if as_utc(task.due_at) < as_utc(now or datetime.now(timezone.utc)) else task.status


def create_task(db: Session, data: TaskCreate) -> Task:
    client_id = data.client_id
    if data.lead_id is not None:
        lead = db.get(Lead, data.lead_id)
        if lead is None:
            raise ValueError("Связанная заявка не найдена")
        if client_id is None:
            client_id = lead.client_id
        elif lead.client_id is not None and lead.client_id != client_id:
            raise ValueError("Заявка не принадлежит выбранному клиенту")
    if client_id is not None and db.get(Client, client_id) is None:
        raise ValueError("Клиент не найден")

    task = Task(
        title=data.title,
        description=data.description,
        client_id=client_id,
        lead_id=data.lead_id,
        assigned_manager=data.assigned_manager,
        due_at=as_utc(data.due_at),
        remind_at=as_utc(data.remind_at) if data.remind_at else None,
        priority=data.priority,
        status="NEW",
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task
