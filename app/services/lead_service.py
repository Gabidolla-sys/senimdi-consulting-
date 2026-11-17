from sqlalchemy.orm import Session

from app.models import Lead
from app.schemas import LeadCreate
from app.telegram import send_telegram_notification
from app.services.client_service import find_or_create_client


def classify_lead(data: LeadCreate) -> str:
    # Internal triage only. This is not a bank score or credit decision.
    if data.phone and data.full_name and data.requested_amount > 0 and data.business_type in {"ИП", "ТОО"}:
        return "MEDIUM_PRIORITY"
    return "NEEDS_REVIEW"


def create_lead(db: Session, data: LeadCreate) -> Lead:
    lead = Lead(**data.model_dump(), priority=classify_lead(data))
    db.add(lead)
    db.flush()
    lead.client = find_or_create_client(db, data, lead.created_at)
    db.commit()
    db.refresh(lead)
    try:
        if send_telegram_notification(lead):
            lead.telegram_notified = True
            db.commit()
    except Exception:
        # Notifications must never roll back or disrupt a persisted lead.
        db.rollback()
        db.refresh(lead)
    return lead
