from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now():
    return datetime.now(timezone.utc)


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    business_type: Mapped[str] = mapped_column(String(30), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    business_age: Mapped[str] = mapped_column(String(100), nullable=False)
    requested_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    purpose: Mapped[str] = mapped_column(String(500), nullable=False)
    comments: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="NEW", nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(30), default="NEEDS_REVIEW", nullable=False, index=True)
    conversation_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    telegram_notified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    assigned_manager: Mapped[str | None] = mapped_column(String(160), nullable=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    messages: Mapped[list["ConversationMessage"]] = relationship(back_populates="lead", cascade="all, delete-orphan", order_by="ConversationMessage.created_at")
    notes: Mapped[list["LeadNote"]] = relationship(back_populates="lead", cascade="all, delete-orphan", order_by="LeadNote.created_at")
    client: Mapped["Client | None"] = relationship(back_populates="leads")
    tasks: Mapped[list["Task"]] = relationship(back_populates="lead", order_by="Task.due_at")


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    normalized_phone: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True, index=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    business_type: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    first_contact_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_contact_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    leads: Mapped[list[Lead]] = relationship(back_populates="client", order_by="Lead.created_at.desc()")
    tasks: Mapped[list["Task"]] = relationship(back_populates="client", order_by="Task.due_at")


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), index=True, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    lead: Mapped[Lead] = relationship(back_populates="messages")


class LeadNote(Base):
    __tablename__ = "lead_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), index=True, nullable=False)
    author: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    lead: Mapped[Lead] = relationship(back_populates="notes")


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id"), nullable=True, index=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"), nullable=True, index=True)
    assigned_manager: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    remind_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    priority: Mapped[str] = mapped_column(String(20), default="MEDIUM", nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="NEW", nullable=False, index=True)
    client: Mapped[Client | None] = relationship(back_populates="tasks")
    lead: Mapped[Lead | None] = relationship(back_populates="tasks")
    notifications: Mapped[list["TaskNotification"]] = relationship(back_populates="task", cascade="all, delete-orphan")

    @property
    def effective_status(self) -> str:
        if self.status != "COMPLETED":
            due_at = self.due_at
            now = datetime.now(timezone.utc)
            if due_at.tzinfo is None:
                due_at = due_at.replace(tzinfo=timezone.utc)
            if due_at < now:
                return "OVERDUE"
        return self.status

    @property
    def client_name(self) -> str | None:
        return self.client.full_name if self.client else None

    @property
    def lead_name(self) -> str | None:
        return self.lead.full_name if self.lead else None


class TaskNotification(Base):
    __tablename__ = "task_notifications"
    __table_args__ = (UniqueConstraint("task_id", "kind", "schedule_key", name="uq_task_notification_schedule"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    schedule_key: Mapped[str] = mapped_column(String(64), nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    task: Mapped[Task] = relationship(back_populates="notifications")
