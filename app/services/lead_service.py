import hashlib
import logging
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Lead
from app.schemas import LeadCreate
from app.telegram import send_telegram_notification
from app.services.client_service import find_or_create_client, normalize_name, normalize_phone

logger = logging.getLogger(__name__)
SUBMISSION_WINDOW_SECONDS = 600
MAX_SUBMISSIONS_PER_IP = 30
MAX_SUBMISSIONS_PER_PHONE = 3
DUPLICATE_WINDOW_SECONDS = 120
_RATE_LIMIT_SALT = secrets.token_bytes(16)
_SUBMISSIONS: dict[bytes, deque[float]] = defaultdict(deque)
_SUBMISSION_LOCK = threading.Lock()
_LEAD_CREATE_LOCK = threading.Lock()


class LeadRateLimitError(Exception):
    def __init__(self, retry_after_seconds: int):
        self.retry_after_seconds = retry_after_seconds
        super().__init__("Too many lead submissions")


def reset_lead_submission_limits() -> None:
    """Clear process-local limits; used by isolated tests only."""
    with _SUBMISSION_LOCK:
        _SUBMISSIONS.clear()


def _fingerprint(kind: str, value: str) -> bytes:
    return hashlib.blake2b(f"{kind}:{value}".encode("utf-8"), key=_RATE_LIMIT_SALT, digest_size=16).digest()


def _recent_duplicate(db: Session, data: LeadCreate, now: datetime) -> Lead | None:
    cutoff = now - timedelta(seconds=DUPLICATE_WINDOW_SECONDS)
    phone_key = normalize_phone(data.phone) or data.phone.strip()
    name_key = normalize_name(data.full_name)
    for lead in db.scalars(select(Lead).order_by(Lead.created_at.desc()).limit(200)):
        created_at = lead.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        if created_at < cutoff:
            break
        if (
            (normalize_phone(lead.phone) or lead.phone.strip()) == phone_key
            and normalize_name(lead.full_name) == name_key
            and lead.business_type.strip().casefold() == data.business_type.strip().casefold()
            and lead.city.strip().casefold() == data.city.strip().casefold()
            and lead.business_age.strip().casefold() == data.business_age.strip().casefold()
            and lead.requested_amount == data.requested_amount
            and lead.purpose.strip().casefold() == data.purpose.strip().casefold()
            and lead.comments.strip().casefold() == data.comments.strip().casefold()
        ):
            return lead
    return None


def _enforce_submission_limits(client_ip: str | None, phone: str) -> None:
    now = time.monotonic()
    keys: list[tuple[bytes, int]] = []
    if client_ip:
        keys.append((_fingerprint("ip", client_ip), MAX_SUBMISSIONS_PER_IP))
    normalized_phone = normalize_phone(phone)
    if normalized_phone:
        keys.append((_fingerprint("phone", normalized_phone), MAX_SUBMISSIONS_PER_PHONE))

    with _SUBMISSION_LOCK:
        cutoff = now - SUBMISSION_WINDOW_SECONDS
        for key in list(_SUBMISSIONS):
            bucket = _SUBMISSIONS[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if not bucket:
                del _SUBMISSIONS[key]
        retry_after = 0
        for key, limit in keys:
            bucket = _SUBMISSIONS[key]
            if len(bucket) >= limit:
                retry_after = max(retry_after, int(SUBMISSION_WINDOW_SECONDS - (now - bucket[0])) + 1)
        if retry_after:
            raise LeadRateLimitError(retry_after)
        for key, _ in keys:
            _SUBMISSIONS[key].append(now)


def classify_lead(data: LeadCreate) -> str:
    # Internal triage only. This is not a bank score or credit decision.
    if data.phone and data.full_name and data.requested_amount > 0 and data.business_type in {"ИП", "ТОО"}:
        return "MEDIUM_PRIORITY"
    return "NEEDS_REVIEW"


def create_lead(db: Session, data: LeadCreate, client_ip: str | None = None) -> Lead:
    now = datetime.now(timezone.utc)
    with _LEAD_CREATE_LOCK:
        duplicate = _recent_duplicate(db, data, now)
        if duplicate is not None:
            logger.info("Duplicate lead submission suppressed lead_id=%s", duplicate.id)
            return duplicate

        _enforce_submission_limits(client_ip, data.phone)
        lead = Lead(**data.model_dump(), priority=classify_lead(data))
        db.add(lead)
        db.flush()
        lead.client = find_or_create_client(db, data, lead.created_at)
        db.commit()
        db.refresh(lead)
    logger.info("Lead created lead_id=%s", lead.id)
    try:
        logger.info("Telegram notification started lead_id=%s", lead.id)
        if send_telegram_notification(lead):
            lead.telegram_notified = True
            db.commit()
        else:
            logger.warning("Telegram notification not confirmed lead_id=%s", lead.id)
    except Exception as exc:
        # Notifications must never roll back or disrupt a persisted lead.
        db.rollback()
        db.refresh(lead)
        logger.error("Telegram notification raised %s lead_id=%s; lead remains saved", type(exc).__name__, lead.id)
    return lead
