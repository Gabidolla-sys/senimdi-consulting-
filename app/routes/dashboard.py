import hmac

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Lead
from app.routes.leads import require_manager

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.post("/auth")
async def manager_login(request: Request):
    try:
        payload = await request.json()
    except (ValueError, UnicodeDecodeError):
        payload = None
    password = payload.get("password") if isinstance(payload, dict) else None
    if not isinstance(password, str) or not password or len(password) > 500:
        raise HTTPException(status_code=401, detail="Неверный пароль менеджера")
    if not settings.manager_password or not hmac.compare_digest(password.encode("utf-8"), settings.manager_password.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Неверный пароль менеджера")
    return {"authenticated": True}


@router.get("/stats")
def dashboard_stats(_: None = Depends(require_manager), db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Lead.status, func.count(Lead.id)).group_by(Lead.status)).all())
    return {
        "total_leads": sum(counts.values()),
        "new_leads": counts.get("NEW", 0),
        "waiting_for_response": counts.get("WAITING_FOR_CUSTOMER", 0),
        "in_progress": counts.get("IN_PROGRESS", 0),
    }
