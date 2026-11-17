from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Task
from app.routes.leads import require_manager
from app.schemas import TaskCreate, TaskDetailOut, TaskOut, TaskPatch, TaskStats
from app.services.task_service import as_utc, create_task, task_status

router = APIRouter(prefix="/api/tasks", tags=["tasks"], dependencies=[Depends(require_manager)])


@router.post("", response_model=TaskOut, status_code=201)
def submit_task(payload: TaskCreate, db: Session = Depends(get_db)):
    try:
        return create_task(db, payload)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("", response_model=list[TaskOut])
def list_tasks(
    status: str | None = None,
    priority: str | None = None,
    manager: str | None = None,
    client_id: int | None = None,
    lead_id: int | None = None,
    db: Session = Depends(get_db),
):
    now = as_utc(datetime.now(timezone.utc)).replace(tzinfo=None)
    query = select(Task)
    if status == "OVERDUE":
        query = query.where(Task.status != "COMPLETED", Task.due_at < now)
    elif status:
        query = query.where(Task.status == status)
        if status != "COMPLETED":
            query = query.where(Task.due_at >= now)
    if priority:
        query = query.where(Task.priority == priority)
    if manager:
        query = query.where(Task.assigned_manager == manager)
    if client_id is not None:
        query = query.where(Task.client_id == client_id)
    if lead_id is not None:
        query = query.where(Task.lead_id == lead_id)
    tasks = list(db.scalars(query.order_by(Task.due_at.asc(), Task.id.asc())))
    return tasks


@router.get("/stats", response_model=TaskStats)
def task_stats(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    today = now.astimezone().date()
    tasks = list(db.scalars(select(Task)))
    return {
        "total": len(tasks),
        "due_today": sum(1 for task in tasks if task_status(task, now) != "COMPLETED" and as_utc(task.due_at).astimezone().date() == today),
        "overdue": sum(1 for task in tasks if task_status(task, now) == "OVERDUE"),
        "completed": sum(1 for task in tasks if task_status(task, now) == "COMPLETED"),
    }


@router.get("/managers", response_model=list[str])
def task_managers(db: Session = Depends(get_db)):
    managers = db.scalars(select(Task.assigned_manager).where(Task.assigned_manager.is_not(None)).distinct().order_by(Task.assigned_manager))
    return [manager for manager in managers if manager]


@router.get("/{task_id}", response_model=TaskDetailOut)
def get_task(task_id: int, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.patch("/{task_id}", response_model=TaskOut)
def patch_task(task_id: int, payload: TaskPatch, db: Session = Depends(get_db)):
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field in {"title", "due_at", "priority", "status"} and value is None:
            raise HTTPException(status_code=422, detail="Не удалось обновить задачу: обязательное поле пустое")
        if field == "description" and value is None:
            value = ""
        if field == "assigned_manager" and value is not None:
            value = value.strip() or None
        if field in {"due_at", "remind_at"} and value is not None:
            value = as_utc(value)
        setattr(task, field, value)
    if updates:
        db.commit()
        db.refresh(task)
    return task
