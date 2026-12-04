from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from .models import Priority, TaskStatus
from .permissions import Role


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


# --- Auth -----------------------------------------------------------------


class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def strong_enough(cls, v: str) -> str:
        if v.isdigit() or v.isalpha():
            raise ValueError("password must contain both letters and numbers")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshIn(BaseModel):
    refresh_token: str


class UserOut(ORM):
    id: str
    email: EmailStr
    full_name: str
    created_at: datetime


# --- Workspaces -------------------------------------------------------------


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class WorkspaceOut(ORM):
    id: str
    name: str
    created_at: datetime


class WorkspaceWithRole(WorkspaceOut):
    role: Role


class MemberIn(BaseModel):
    email: EmailStr
    role: Role = Role.MEMBER


class MemberUpdate(BaseModel):
    role: Role


class MemberOut(BaseModel):
    user: UserOut
    role: Role


# --- Projects ----------------------------------------------------------------


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    archived: bool | None = None


class ProjectOut(ORM):
    id: str
    workspace_id: str
    name: str
    description: str
    archived: bool
    created_at: datetime


class ProjectStats(BaseModel):
    project_id: str
    total: int
    by_status: dict[TaskStatus, int]
    overdue: int
    completion_rate: float


# --- Tasks ---------------------------------------------------------------------


def _clean_labels(v: list[str]) -> list[str]:
    seen: list[str] = []
    for label in v:
        label = label.strip().lower()
        if label and label not in seen:
            seen.append(label[:30])
    return seen[:10]


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10_000)
    status: TaskStatus = TaskStatus.TODO
    priority: Priority = Priority.MEDIUM
    due_date: date | None = None
    labels: list[str] = Field(default_factory=list)
    assignee_id: str | None = None

    @field_validator("labels")
    @classmethod
    def clean(cls, v: list[str]) -> list[str]:
        return _clean_labels(v)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    status: TaskStatus | None = None
    priority: Priority | None = None
    due_date: date | None = None
    labels: list[str] | None = None
    assignee_id: str | None = None

    @field_validator("labels")
    @classmethod
    def clean(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _clean_labels(v)


class TaskOut(ORM):
    id: str
    project_id: str
    title: str
    description: str
    status: TaskStatus
    priority: Priority
    due_date: date | None
    labels: list[str]
    assignee_id: str | None
    created_by_id: str
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class CommentOut(ORM):
    id: str
    task_id: str
    author_id: str
    body: str
    created_at: datetime


class ActivityOut(ORM):
    id: str
    actor_id: str | None
    action: str
    entity_type: str
    entity_id: str
    changes: dict[str, Any]
    created_at: datetime
