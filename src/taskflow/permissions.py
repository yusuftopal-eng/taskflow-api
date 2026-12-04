from enum import StrEnum


class Role(StrEnum):
    VIEWER = "viewer"
    MEMBER = "member"
    ADMIN = "admin"
    OWNER = "owner"


_RANK = {Role.VIEWER: 0, Role.MEMBER: 1, Role.ADMIN: 2, Role.OWNER: 3}


def has_at_least(role: Role, required: Role) -> bool:
    return _RANK[role] >= _RANK[required]


def can_assign_role(actor: Role, target: Role) -> bool:
    """Admins manage members below them; only owners can grant admin or owner."""
    if actor == Role.OWNER:
        return True
    return actor == Role.ADMIN and _RANK[target] < _RANK[Role.ADMIN]
