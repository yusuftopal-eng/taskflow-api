from datetime import date
from enum import StrEnum

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import Select, String, case, cast, func, or_, select

from .. import activity
from ..db import utcnow
from ..deps import DB, CurrentUser, load_project, load_task, membership_for
from ..models import Comment, Priority, Task, TaskStatus
from ..permissions import Role
from ..schemas import CommentIn, CommentOut, Page, TaskIn, TaskOut, TaskUpdate

router = APIRouter(tags=["tasks"])


class SortField(StrEnum):
    CREATED = "created_at"
    DUE = "due_date"
    PRIORITY = "priority"
    UPDATED = "updated_at"


_PRIORITY_ORDER = {Priority.LOW: 0, Priority.MEDIUM: 1, Priority.HIGH: 2, Priority.URGENT: 3}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _check_assignee(db: DB, workspace_id: str, assignee_id: str | None) -> None:
    if assignee_id is not None and membership_for(db, workspace_id, assignee_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "assignee must be a member of the workspace")


@router.post("/projects/{project_id}/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(project_id: str, body: TaskIn, user: CurrentUser, db: DB) -> Task:
    project, _ = load_project(db, user, project_id, Role.MEMBER)
    if project.archived:
        raise HTTPException(status.HTTP_409_CONFLICT, "project is archived")
    _check_assignee(db, project.workspace_id, body.assignee_id)
    task = Task(project_id=project.id, created_by_id=user.id, **body.model_dump())
    if task.status == TaskStatus.DONE:
        task.completed_at = utcnow()
    db.add(task)
    db.flush()
    activity.record(
        db,
        workspace_id=project.workspace_id,
        actor_id=user.id,
        action="task.created",
        entity_type="task",
        entity_id=task.id,
        changes={"title": {"from": None, "to": task.title}},
    )
    db.commit()
    return task


def _filtered(
    project_id: str,
    status_: list[TaskStatus] | None,
    priority: list[Priority] | None,
    assignee_id: str | None,
    label: str | None,
    q: str | None,
    due_before: date | None,
    overdue: bool,
) -> Select[Task]:
    stmt = select(Task).where(Task.project_id == project_id)
    if status_:
        stmt = stmt.where(Task.status.in_(status_))
    if priority:
        stmt = stmt.where(Task.priority.in_(priority))
    if assignee_id == "none":
        stmt = stmt.where(Task.assignee_id.is_(None))
    elif assignee_id:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    if q:
        like = f"%{_escape_like(q.lower())}%"
        stmt = stmt.where(
            or_(func.lower(Task.title).like(like, escape="\\"), func.lower(Task.description).like(like, escape="\\"))
        )
    if label:
        # Labels are stored lower-case as a JSON array; matching the quoted value works on SQLite and PostgreSQL.
        stmt = stmt.where(cast(Task.labels, String).like(f'%"{_escape_like(label.lower())}"%', escape="\\"))
    if due_before:
        stmt = stmt.where(Task.due_date <= due_before)
    if overdue:
        stmt = stmt.where(Task.due_date < date.today(), Task.status != TaskStatus.DONE)
    return stmt


@router.get("/projects/{project_id}/tasks", response_model=Page[TaskOut])
def list_tasks(
    project_id: str,
    user: CurrentUser,
    db: DB,
    status_: list[TaskStatus] | None = Query(None, alias="status"),
    priority: list[Priority] | None = Query(None),
    assignee_id: str | None = Query(None, description='User id, or "none" for unassigned'),
    label: str | None = Query(None, max_length=30),
    q: str | None = Query(None, max_length=100, description="Search in title and description"),
    due_before: date | None = None,
    overdue: bool = False,
    sort: SortField = SortField.CREATED,
    order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page[TaskOut]:
    project, _ = load_project(db, user, project_id, Role.VIEWER)
    stmt = _filtered(project.id, status_, priority, assignee_id, label, q, due_before, overdue)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    if sort == SortField.PRIORITY:
        key = case(*((Task.priority == p, rank) for p, rank in _PRIORITY_ORDER.items()), else_=0)
    else:
        key = getattr(Task, sort.value)
    ordering = key.desc() if order == "desc" else key.asc()
    # Tasks without a due date always sort last; ties break by id for stable pagination.
    tie_breakers = [Task.due_date.is_(None)] if sort == SortField.DUE else []
    stmt = stmt.order_by(*tie_breakers, ordering, Task.id).limit(limit).offset(offset)

    items = db.scalars(stmt).all()
    return Page(items=[TaskOut.model_validate(t) for t in items], total=total, limit=limit, offset=offset)


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: str, user: CurrentUser, db: DB) -> Task:
    task, _, _ = load_task(db, user, task_id, Role.VIEWER)
    return task


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: str, body: TaskUpdate, user: CurrentUser, db: DB) -> Task:
    task, project, _ = load_task(db, user, task_id, Role.MEMBER)
    data = body.model_dump(exclude_unset=True)
    if "assignee_id" in data:
        _check_assignee(db, project.workspace_id, data["assignee_id"])
    before = {k: getattr(task, k) for k in data}
    for key, value in data.items():
        setattr(task, key, value)
    if "status" in data:
        task.completed_at = utcnow() if task.status == TaskStatus.DONE else None
    changes = activity.diff(before, data)
    if changes:
        activity.record(
            db,
            workspace_id=project.workspace_id,
            actor_id=user.id,
            action="task.updated",
            entity_type="task",
            entity_id=task.id,
            changes=changes,
        )
    db.commit()
    return task


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: str, user: CurrentUser, db: DB) -> None:
    task, project, membership = load_task(db, user, task_id, Role.MEMBER)
    # Members may delete their own tasks; admins and owners may delete any task.
    if membership.role == Role.MEMBER and task.created_by_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "members can only delete tasks they created")
    activity.record(
        db,
        workspace_id=project.workspace_id,
        actor_id=user.id,
        action="task.deleted",
        entity_type="task",
        entity_id=task.id,
        changes={"title": {"from": task.title, "to": None}},
    )
    db.delete(task)
    db.commit()


@router.post("/tasks/{task_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
def add_comment(task_id: str, body: CommentIn, user: CurrentUser, db: DB) -> Comment:
    task, project, _ = load_task(db, user, task_id, Role.MEMBER)
    comment = Comment(task_id=task.id, author_id=user.id, body=body.body.strip())
    db.add(comment)
    db.flush()
    activity.record(
        db,
        workspace_id=project.workspace_id,
        actor_id=user.id,
        action="comment.added",
        entity_type="task",
        entity_id=task.id,
    )
    db.commit()
    return comment


@router.get("/tasks/{task_id}/comments", response_model=list[CommentOut])
def list_comments(task_id: str, user: CurrentUser, db: DB) -> list[Comment]:
    task, _, _ = load_task(db, user, task_id, Role.VIEWER)
    return list(db.scalars(select(Comment).where(Comment.task_id == task.id).order_by(Comment.created_at)).all())
