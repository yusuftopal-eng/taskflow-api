from datetime import date

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select

from .. import activity
from ..deps import DB, CurrentUser, load_project, require_role
from ..models import Project, Task, TaskStatus
from ..permissions import Role
from ..schemas import ProjectIn, ProjectOut, ProjectStats, ProjectUpdate

router = APIRouter(tags=["projects"])


@router.post("/workspaces/{workspace_id}/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(workspace_id: str, body: ProjectIn, user: CurrentUser, db: DB) -> Project:
    require_role(db, user, workspace_id, Role.ADMIN)
    project = Project(workspace_id=workspace_id, name=body.name.strip(), description=body.description)
    db.add(project)
    db.flush()
    activity.record(
        db,
        workspace_id=workspace_id,
        actor_id=user.id,
        action="project.created",
        entity_type="project",
        entity_id=project.id,
    )
    db.commit()
    return project


@router.get("/workspaces/{workspace_id}/projects", response_model=list[ProjectOut])
def list_projects(
    workspace_id: str,
    user: CurrentUser,
    db: DB,
    include_archived: bool = Query(False),
) -> list[Project]:
    require_role(db, user, workspace_id, Role.VIEWER)
    q = select(Project).where(Project.workspace_id == workspace_id)
    if not include_archived:
        q = q.where(Project.archived.is_(False))
    return list(db.scalars(q.order_by(Project.created_at)).all())


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, user: CurrentUser, db: DB) -> Project:
    project, _ = load_project(db, user, project_id, Role.VIEWER)
    return project


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, body: ProjectUpdate, user: CurrentUser, db: DB) -> Project:
    project, _ = load_project(db, user, project_id, Role.ADMIN)
    data = body.model_dump(exclude_unset=True)
    before = {k: getattr(project, k) for k in data}
    for key, value in data.items():
        setattr(project, key, value)
    changes = activity.diff(before, data)
    if changes:
        activity.record(
            db,
            workspace_id=project.workspace_id,
            actor_id=user.id,
            action="project.updated",
            entity_type="project",
            entity_id=project.id,
            changes=changes,
        )
    db.commit()
    return project


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, user: CurrentUser, db: DB) -> None:
    project, _ = load_project(db, user, project_id, Role.ADMIN)
    activity.record(
        db,
        workspace_id=project.workspace_id,
        actor_id=user.id,
        action="project.deleted",
        entity_type="project",
        entity_id=project.id,
        changes={"name": {"from": project.name, "to": None}},
    )
    db.delete(project)
    db.commit()


@router.get("/projects/{project_id}/stats", response_model=ProjectStats)
def project_stats(project_id: str, user: CurrentUser, db: DB) -> ProjectStats:
    project, _ = load_project(db, user, project_id, Role.VIEWER)
    counts = dict(
        db.execute(select(Task.status, func.count()).where(Task.project_id == project.id).group_by(Task.status)).all()
    )
    by_status = {s: int(counts.get(s, 0)) for s in TaskStatus}
    total = sum(by_status.values())
    overdue = (
        db.scalar(
            select(func.count()).where(
                Task.project_id == project.id, Task.status != TaskStatus.DONE, Task.due_date < date.today()
            )
        )
        or 0
    )
    rate = round(by_status[TaskStatus.DONE] / total, 3) if total else 0.0
    return ProjectStats(project_id=project.id, total=total, by_status=by_status, overdue=overdue, completion_rate=rate)
