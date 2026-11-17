from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Status = Literal["NEW", "IN_PROGRESS", "WAITING_FOR_CUSTOMER", "COMPLETED", "REJECTED"]
Priority = Literal["HIGH_PRIORITY", "MEDIUM_PRIORITY", "NEEDS_REVIEW"]


class LeadCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    phone: str = Field(min_length=7, max_length=40)
    business_type: str = Field(min_length=1, max_length=30)
    city: str = Field(min_length=1, max_length=100)
    business_age: str = Field(min_length=1, max_length=100)
    requested_amount: int = Field(gt=0, le=10_000_000_000)
    purpose: str = Field(min_length=2, max_length=500)
    comments: str = Field(default="", max_length=4000)
    conversation_summary: str = Field(default="", max_length=4000)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        digits = sum(ch.isdigit() for ch in value)
        if digits < 7:
            raise ValueError("Enter a valid phone number")
        return value.strip()

    @field_validator("full_name", "city", "purpose", "business_age")
    @classmethod
    def trim_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class LeadPatch(BaseModel):
    status: Status | None = None
    assigned_manager: str | None = Field(default=None, max_length=160)


class LeadNoteCreate(BaseModel):
    author: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("author", "content")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class LeadNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author: str
    content: str
    created_at: datetime


class ConversationMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    role: str
    content: str
    created_at: datetime


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    phone: str
    business_type: str
    city: str
    business_age: str
    requested_amount: int
    purpose: str
    comments: str
    status: Status
    priority: Priority
    conversation_summary: str
    assigned_manager: str | None = None
    client_id: int | None = None
    created_at: datetime


class LeadDetailOut(LeadOut):
    messages: list[ConversationMessageOut] = Field(default_factory=list)
    notes: list[LeadNoteOut] = Field(default_factory=list)


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    phone: str | None
    city: str
    business_type: str
    first_contact_at: datetime
    last_contact_at: datetime
    request_count: int


TaskStatus = Literal["NEW", "IN_PROGRESS", "COMPLETED", "OVERDUE"]
TaskEditableStatus = Literal["NEW", "IN_PROGRESS", "COMPLETED"]
TaskPriority = Literal["LOW", "MEDIUM", "HIGH"]


class TaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=4000)
    client_id: int | None = None
    lead_id: int | None = None
    assigned_manager: str | None = Field(default=None, max_length=160)
    due_at: datetime
    remind_at: datetime | None = None
    priority: TaskPriority = "MEDIUM"

    @field_validator("title")
    @classmethod
    def trim_task_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value

    @field_validator("description")
    @classmethod
    def trim_description(cls, value: str) -> str:
        return value.strip()

    @field_validator("assigned_manager")
    @classmethod
    def trim_manager(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    assigned_manager: str | None = Field(default=None, max_length=160)
    due_at: datetime | None = None
    remind_at: datetime | None = None
    priority: TaskPriority | None = None
    status: TaskEditableStatus | None = None

    @field_validator("title")
    @classmethod
    def trim_patch_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Название задачи не может быть пустым")
        return value

    @field_validator("description")
    @classmethod
    def trim_patch_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("assigned_manager")
    @classmethod
    def trim_manager(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class TaskNotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: str
    attempted_at: datetime
    sent_at: datetime | None
    delivery_status: str


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str
    client_id: int | None
    client_name: str | None = Field(default=None, validation_alias="client_name")
    lead_id: int | None
    lead_name: str | None = Field(default=None, validation_alias="lead_name")
    assigned_manager: str | None
    created_at: datetime
    due_at: datetime
    remind_at: datetime | None
    priority: TaskPriority
    status: TaskStatus = Field(validation_alias="effective_status")


class TaskDetailOut(TaskOut):
    notifications: list[TaskNotificationOut] = Field(default_factory=list)


class ClientDetailOut(ClientOut):
    leads: list[LeadDetailOut] = Field(default_factory=list)
    tasks: list[TaskOut] = Field(default_factory=list)


class TaskStats(BaseModel):
    total: int
    due_today: int
    overdue: int
    completed: int


class ChatMessage(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=2000)


class ChatBackRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)


class ChatReply(BaseModel):
    reply: str
    application_active: bool = False
    can_go_back: bool = False
    lead_id: int | None = None
