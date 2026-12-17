"""RBAC role definitions and authorization helpers."""

from enum import StrEnum


class SystemRole(StrEnum):
    """Global platform roles."""

    SYSTEM_ADMIN = "system_admin"
    MEMBER = "member"


class WorkspaceRole(StrEnum):
    """Roles scoped to a workspace."""

    WORKSPACE_ADMIN = "workspace_admin"
    EDITOR = "editor"
    CONTRIBUTOR = "contributor"
    VIEWER = "viewer"


class SpaceRole(StrEnum):
    """Roles scoped to a Confluence space."""

    SPACE_ADMIN = "space_admin"
    EDITOR = "editor"
    CONTRIBUTOR = "contributor"
    VIEWER = "viewer"


ALL_RBAC_ROLES = (
    SystemRole.SYSTEM_ADMIN,
    WorkspaceRole.WORKSPACE_ADMIN,
    SpaceRole.SPACE_ADMIN,
    WorkspaceRole.EDITOR,
    WorkspaceRole.CONTRIBUTOR,
    WorkspaceRole.VIEWER,
)


def is_system_admin(system_role: str) -> bool:
    """Return True if the role grants platform-wide administration rights."""
    return system_role == SystemRole.SYSTEM_ADMIN
