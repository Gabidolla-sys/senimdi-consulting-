"""Client matching and safe linking of historical applications."""
import re
from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Client, Lead
from app.schemas import LeadCreate


def normalize_phone(phone: str | None) -> str | None:
    """Return a conservative digit-only phone key, or None if not reliable."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 10 or len(digits) > 15:
        return None
    # Kazakhstan national notation: 8 7xx... and 7xx... map to +7 7xx...
    if len(digits) == 11 and digits.startswith("87"):
        return "7" + digits[1:]
    if len(digits) == 10 and digits.startswith("7"):
        return "7" + digits
    return digits


def normalize_name(name: str | None) -> str:
    return " ".join((name or "").casefold().split())


def _same_phone_clients(db: Session, normalized_phone: str) -> list[Client]:
    candidates = list(db.scalars(select(Client).where(Client.normalized_phone == normalized_phone)))
    # Older ambiguous profiles deliberately have no unique key. Include them
    # when deciding whether a future match is still unambiguous.
    for client in db.scalars(select(Client).where(Client.normalized_phone.is_(None))):
        if normalize_phone(client.phone) == normalized_phone:
            candidates.append(client)
    return candidates


def find_or_create_client(db: Session, data: LeadCreate, created_at: datetime) -> Client:
    normalized = normalize_phone(data.phone)
    candidates = _same_phone_clients(db, normalized) if normalized else []
    name_key = normalize_name(data.full_name)

    if len(candidates) == 1 and normalize_name(candidates[0].full_name) == name_key:
        client = candidates[0]
        client.full_name = data.full_name.strip()
        client.phone = data.phone.strip() or None
        client.city = data.city.strip()
        client.business_type = data.business_type.strip()
        client.last_contact_at = created_at
        client.request_count += 1
        return client

    # A valid number is indexed only when it has no conflicting existing
    # profile. Missing/short numbers and identity conflicts remain separate.
    client = Client(
        full_name=data.full_name.strip(),
        phone=data.phone.strip() or None,
        normalized_phone=normalized if normalized and not candidates else None,
        city=data.city.strip(),
        business_type=data.business_type.strip(),
        first_contact_at=created_at,
        last_contact_at=created_at,
        request_count=1,
    )
    db.add(client)
    db.flush()
    return client


def backfill_clients(db: Session) -> None:
    """Link legacy leads without merging ambiguous phone/name groups."""
    unlinked = list(db.scalars(select(Lead).where(Lead.client_id.is_(None)).order_by(Lead.created_at, Lead.id)))
    groups: dict[str | None, list[Lead]] = defaultdict(list)
    for lead in unlinked:
        groups[normalize_phone(lead.phone)].append(lead)

    for normalized, leads in groups.items():
        by_name: dict[str, list[Lead]] = defaultdict(list)
        for lead in leads:
            by_name[normalize_name(lead.full_name)].append(lead)
        # Repeated numbers with conflicting names are ambiguous. Keep each
        # application in its own client profile, with no phone matching key.
        ambiguous = normalized is None or len(by_name) > 1
        if ambiguous:
            for lead in leads:
                client = Client(
                    full_name=lead.full_name,
                    phone=lead.phone or None,
                    normalized_phone=None,
                    city=lead.city,
                    business_type=lead.business_type,
                    first_contact_at=lead.created_at,
                    last_contact_at=lead.created_at,
                    request_count=1,
                )
                db.add(client)
                db.flush()
                lead.client_id = client.id
            continue

        # A group with one phone and one name is a safe historical match.
        group = next(iter(by_name.values()))
        first = group[0]
        last = group[-1]
        candidates = _same_phone_clients(db, normalized)
        client = candidates[0] if len(candidates) == 1 else None
        if len(candidates) > 1 or (client and normalize_name(client.full_name) != normalize_name(first.full_name)):
            # Existing key conflicts with this person's name; preserve separately.
            for lead in group:
                separate = Client(
                    full_name=lead.full_name,
                    phone=lead.phone or None,
                    normalized_phone=None,
                    city=lead.city,
                    business_type=lead.business_type,
                    first_contact_at=lead.created_at,
                    last_contact_at=lead.created_at,
                    request_count=1,
                )
                db.add(separate)
                db.flush()
                lead.client_id = separate.id
            continue
        if client is None:
            client = Client(
                full_name=last.full_name,
                phone=last.phone or None,
                normalized_phone=normalized,
                city=last.city,
                business_type=last.business_type,
                first_contact_at=first.created_at,
                last_contact_at=last.created_at,
                request_count=len(group),
            )
            db.add(client)
            db.flush()
        else:
            if client.normalized_phone is None:
                client.normalized_phone = normalized
            client.request_count += len(group)
            client.last_contact_at = last.created_at
            client.city = last.city
            client.business_type = last.business_type
            client.phone = last.phone or client.phone
            client.full_name = last.full_name
        for lead in group:
            lead.client_id = client.id
    db.commit()
