from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from .. import activity
from ..deps import DB, CurrentUser, membership_for, require_role
from ..models import Activity, Membership, User, Workspace
from ..permissions import Role, can_assign_role
from ..schemas import (
    ActivityOut,
    MemberIn,
    MemberOut,
    MemberUpdate,
    Page,
    UserOut,
    WorkspaceIn,
    WorkspaceOut,
    WorkspaceWithRole,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.post("", response_model=WorkspaceWithRole, status_code=status.HTTP_201_CREATED)
def create_workspace(body: WorkspaceIn, user: CurrentUser, db: DB) -> WorkspaceWithRole:
    ws = Workspace(name=body.name.strip())
    db.add(ws)
    db.flush()
    db.add(Membership(workspace_id=ws.id, user_id=user.id, role=Role.OWNER))
    activity.record(
        db, workspace_id=ws.id, actor_id=user.id, action="workspace.created", entity_type="workspace", entity_id=ws.id
    )
    db.commit()
    return WorkspaceWithRole(id=ws.id, name=ws.name, created_at=ws.created_at, role=Role.OWNER)


@router.get("", response_model=list[WorkspaceWithRole])
def list_workspaces(user: CurrentUser, db: DB) -> list[WorkspaceWithRole]:
    rows = db.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.created_at)
    ).all()
    return [WorkspaceWithRole(id=w.id, name=w.name, created_at=w.created_at, role=r) for w, r in rows]


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
def rename_workspace(workspace_id: str, body: WorkspaceIn, user: CurrentUser, db: DB) -> Workspace:
    require_role(db, user, workspace_id, Role.ADMIN)
    ws = db.get(Workspace, workspace_id)
    assert ws is not None
    changes = activity.diff({"name": ws.name}, {"name": body.name.strip()})
    ws.name = body.name.strip()
    activity.record(
        db,
        workspace_id=ws.id,
        actor_id=user.id,
        action="workspace.renamed",
        entity_type="workspace",
        entity_id=ws.id,
        changes=changes,
    )
    db.commit()
    return ws


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace(workspace_id: str, user: CurrentUser, db: DB) -> None:
    require_role(db, user, workspace_id, Role.OWNER)
    ws = db.get(Workspace, workspace_id)
    db.delete(ws)
    db.commit()


@router.get("/{workspace_id}/members", response_model=list[MemberOut])
def list_members(workspace_id: str, user: CurrentUser, db: DB) -> list[MemberOut]:
    require_role(db, user, workspace_id, Role.VIEWER)
    rows = db.execute(
        select(User, Membership.role)
        .join(Membership)
        .where(Membership.workspace_id == workspace_id)
        .order_by(User.full_name)
    ).all()
    return [MemberOut(user=UserOut.model_validate(u), role=r) for u, r in rows]


@router.post("/{workspace_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_member(workspace_id: str, body: MemberIn, user: CurrentUser, db: DB) -> MemberOut:
    actor = require_role(db, user, workspace_id, Role.ADMIN)
    if not can_assign_role(actor.role, body.role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"you cannot grant the {body.role.value} role")
    target = db.scalar(select(User).where(User.email == body.email.lower()))
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no user with that email")
    if membership_for(db, workspace_id, target.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "user is already a member")
    db.add(Membership(workspace_id=workspace_id, user_id=target.id, role=body.role))
    activity.record(
        db,
        workspace_id=workspace_id,
        actor_id=user.id,
        action="member.added",
        entity_type="user",
        entity_id=target.id,
        changes={"role": {"from": None, "to": body.role.value}},
    )
    db.commit()
    return MemberOut(user=UserOut.model_validate(target), role=body.role)


def _owner_count(db: DB, workspace_id: str) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.workspace_id == workspace_id, Membership.role == Role.OWNER)
        )
        or 0
    )


@router.patch("/{workspace_id}/members/{user_id}", response_model=MemberOut)
def change_role(workspace_id: str, user_id: str, body: MemberUpdate, user: CurrentUser, db: DB) -> MemberOut:
    actor = require_role(db, user, workspace_id, Role.ADMIN)
    target = membership_for(db, workspace_id, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "member not found")
    if not (can_assign_role(actor.role, body.role) and can_assign_role(actor.role, target.role)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "insufficient role to make this change")
    if target.role == Role.OWNER and body.role != Role.OWNER and _owner_count(db, workspace_id) == 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "a workspace needs at least one owner")
    changes = activity.diff({"role": target.role}, {"role": body.role})
    target.role = body.role
    activity.record(
        db,
        workspace_id=workspace_id,
        actor_id=user.id,
        action="member.role_changed",
        entity_type="user",
        entity_id=user_id,
        changes=changes,
    )
    db.commit()
    return MemberOut(user=UserOut.model_validate(target.user), role=target.role)


@router.delete("/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(workspace_id: str, user_id: str, user: CurrentUser, db: DB) -> None:
    leaving_self = user_id == user.id
    actor = require_role(db, user, workspace_id, Role.VIEWER if leaving_self else Role.ADMIN)
    target = membership_for(db, workspace_id, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "member not found")
    if not leaving_self and not can_assign_role(actor.role, target.role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "insufficient role to remove this member")
    if target.role == Role.OWNER and _owner_count(db, workspace_id) == 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "a workspace needs at least one owner")
    db.delete(target)
    activity.record(
        db, workspace_id=workspace_id, actor_id=user.id, action="member.removed", entity_type="user", entity_id=user_id
    )
    db.commit()


@router.get("/{workspace_id}/activity", response_model=Page[ActivityOut])
def workspace_activity(
    workspace_id: str,
    user: CurrentUser,
    db: DB,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[ActivityOut]:
    require_role(db, user, workspace_id, Role.VIEWER)
    base = select(Activity).where(Activity.workspace_id == workspace_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = db.scalars(base.order_by(Activity.created_at.desc()).limit(limit).offset(offset)).all()
    return Page(items=[ActivityOut.model_validate(a) for a in items], total=total, limit=limit, offset=offset)
