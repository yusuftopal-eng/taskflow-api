from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Membership, Project, Task, User
from .permissions import Role, has_at_least
from .security import TokenError, decode_token

DB = Annotated[Session, Depends(get_db)]
_bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    if creds is None:
        raise _unauthorized("not authenticated")
    try:
        user_id, version = decode_token(creds.credentials, "access")
    except TokenError as exc:
        raise _unauthorized(str(exc)) from exc
    user = db.get(User, user_id)
    if user is None or user.token_version != version:
        raise _unauthorized("session no longer valid")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def membership_for(db: Session, workspace_id: str, user_id: str) -> Membership | None:
    return db.scalar(select(Membership).where(Membership.workspace_id == workspace_id, Membership.user_id == user_id))


def require_role(db: Session, user: User, workspace_id: str, required: Role) -> Membership:
    """
    Returns the caller's membership or raises.

    Non-members get 404 rather than 403 so the API does not reveal which workspaces exist.
    """
    membership = membership_for(db, workspace_id, user.id)
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "workspace not found")
    if not has_at_least(membership.role, required):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"requires {required.value} role")
    return membership


def load_project(db: Session, user: User, project_id: str, required: Role) -> tuple[Project, Membership]:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found")
    try:
        membership = require_role(db, user, project.workspace_id, required)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "project not found") from exc
        raise
    return project, membership


def load_task(db: Session, user: User, task_id: str, required: Role) -> tuple[Task, Project, Membership]:
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "task not found")
    try:
        project, membership = load_project(db, user, task.project_id, required)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "task not found") from exc
        raise
    return task, project, membership
