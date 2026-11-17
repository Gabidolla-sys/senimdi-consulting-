from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Client
from app.routes.leads import require_manager
from app.schemas import ClientDetailOut, ClientOut
from app.services.client_service import normalize_phone

router = APIRouter(prefix="/api/clients", tags=["clients"], dependencies=[Depends(require_manager)])


@router.get("", response_model=list[ClientOut])
def list_clients(search: str | None = None, db: Session = Depends(get_db)):
    query = select(Client)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters = [Client.full_name.ilike(pattern), Client.phone.ilike(pattern)]
        normalized = normalize_phone(search)
        if normalized:
            filters.append(Client.normalized_phone == normalized)
        query = query.where(or_(*filters))
    return list(db.scalars(query.order_by(Client.last_contact_at.desc(), Client.id.desc())))


@router.get("/{client_id}", response_model=ClientDetailOut)
def get_client(client_id: int, db: Session = Depends(get_db)):
    client = db.get(Client, client_id)
    if client is None:
        raise HTTPException(status_code=404, detail="Client not found")
    return client
