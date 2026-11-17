from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Lead, LeadNote
from app.schemas import LeadCreate, LeadDetailOut, LeadNoteCreate, LeadNoteOut, LeadOut, LeadPatch
from app.services.lead_service import LeadRateLimitError, create_lead

router = APIRouter(prefix="/api/leads", tags=["leads"])


def require_manager(x_manager_password: str | None = Header(default=None)):
    if not settings.manager_password or x_manager_password != settings.manager_password:
        raise HTTPException(status_code=401, detail="Manager authentication required")


@router.post("", response_model=LeadOut, status_code=201)
def submit_lead(payload: LeadCreate, request: Request, db: Session = Depends(get_db)):
    try:
        client_ip = request.client.host if request.client else None
        return create_lead(db, payload, client_ip=client_ip)
    except LeadRateLimitError as error:
        raise HTTPException(
            status_code=429,
            detail="Слишком много заявок. Пожалуйста, подождите и попробуйте ещё раз.",
            headers={"Retry-After": str(error.retry_after_seconds)},
        ) from error


@router.get("", response_model=list[LeadOut], dependencies=[Depends(require_manager)])
def list_leads(search: str | None = None, status: str | None = None, priority: str | None = None, db: Session = Depends(get_db)):
    query = select(Lead)
    if search:
        query = query.where(or_(Lead.full_name.ilike(f"%{search}%"), Lead.phone.ilike(f"%{search}%")))
    if status:
        query = query.where(Lead.status == status)
    if priority:
        query = query.where(Lead.priority == priority)
    return list(db.scalars(query.order_by(Lead.created_at.desc())))


@router.get("/{lead_id}", response_model=LeadDetailOut, dependencies=[Depends(require_manager)])
def get_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


@router.post("/{lead_id}/notes", response_model=LeadNoteOut, status_code=201, dependencies=[Depends(require_manager)])
def add_note(lead_id: int, payload: LeadNoteCreate, db: Session = Depends(get_db)):
    if not db.get(Lead, lead_id):
        raise HTTPException(status_code=404, detail="Lead not found")
    note = LeadNote(lead_id=lead_id, author=payload.author, content=payload.content)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.patch("/{lead_id}", response_model=LeadOut, dependencies=[Depends(require_manager)])
def patch_lead(lead_id: int, payload: LeadPatch, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "assigned_manager" and value is not None:
            value = value.strip() or None
        setattr(lead, field, value)
    if updates:
        db.commit()
        db.refresh(lead)
    return lead
