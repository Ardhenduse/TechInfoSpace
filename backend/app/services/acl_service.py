"""Centralized RBAC & Resource ACL resolution for workspaces, spaces, and pages."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.permissions import SpaceRole, WorkspaceRole, is_system_admin
from app.database.models.page import Page, PageRestriction
from app.database.models.space import Space, SpacePermission
from app.database.models.user import User
from app.database.models.user_document import UserDocument
from app.database.models.workspace import Group, GroupMember, WorkspaceMember

_ROLE_RANK: dict[str, int] = {
    "viewer": 1,
    "contributor": 2,
    "editor": 3,
    "space_admin": 4,
    "workspace_admin": 4,
}


@dataclass(frozen=True)
class PageAccess:
    """Resolved effective permissions for a user on a page."""

    can_read: bool
    can_edit: bool
    can_admin: bool


def role_at_least(role: str | None, minimum_role: str) -> bool:
    """Return True if role meets or exceeds minimum_role rank."""
    if role is None:
        return False
    return _ROLE_RANK.get(role, 0) >= _ROLE_RANK.get(minimum_role, 99)


async def get_user_group_ids(
    db: AsyncSession, *, user_id: UUID, workspace_id: UUID
) -> list[UUID]:
    """Return all group IDs the user belongs to within a workspace."""
    stmt = (
        select(GroupMember.group_id)
        .join(Group, Group.id == GroupMember.group_id)
        .where(GroupMember.user_id == user_id, Group.workspace_id == workspace_id)
    )
    rows = await db.scalars(stmt)
    return list(rows.all())


async def resolve_workspace_role(
    db: AsyncSession, *, user: User, workspace_id: UUID
) -> str | None:
    """Resolve user's effective role in a workspace."""
    if is_system_admin(user.system_role):
        return WorkspaceRole.WORKSPACE_ADMIN.value

    member = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    return member.role if member else None


async def require_workspace_role(
    db: AsyncSession,
    *,
    user: User,
    workspace_id: UUID,
    minimum_role: str = WorkspaceRole.VIEWER.value,
) -> str:
    """Verify user has at least minimum_role in the workspace."""
    role = await resolve_workspace_role(db, user=user, workspace_id=workspace_id)
    if not role_at_least(role, minimum_role):
        raise AppError(
            status_code=403,
            code="WORKSPACE_FORBIDDEN",
            message="You do not have permission for this workspace operation.",
        )
    assert role is not None
    return role


async def resolve_space_role(
    db: AsyncSession, *, user: User, space: Space
) -> str | None:
    """Resolve user's effective role in a space considering private space rules and groups."""
    ws_role = await resolve_workspace_role(db, user=user, workspace_id=space.workspace_id)
    if ws_role is None:
        return None
    if ws_role == WorkspaceRole.WORKSPACE_ADMIN.value:
        return SpaceRole.SPACE_ADMIN.value

    group_ids = await get_user_group_ids(db, user_id=user.id, workspace_id=space.workspace_id)
    principal_filters = [
        (SpacePermission.principal_type == "user") & (SpacePermission.principal_id == user.id)
    ]
    if group_ids:
        principal_filters.append(
            (SpacePermission.principal_type == "group")
            & (SpacePermission.principal_id.in_(group_ids))
        )

    explicit_perms = list(
        (
            await db.scalars(
                select(SpacePermission).where(
                    SpacePermission.space_id == space.id,
                    or_(*principal_filters),
                )
            )
        ).all()
    )

    best_explicit: str | None = None
    for perm in explicit_perms:
        if _ROLE_RANK.get(perm.role, 0) > _ROLE_RANK.get(best_explicit or "", 0):
            best_explicit = perm.role

    if space.is_private:
        return best_explicit

    if best_explicit and _ROLE_RANK.get(best_explicit, 0) > _ROLE_RANK.get(ws_role, 0):
        return best_explicit
    return ws_role


async def require_space_role(
    db: AsyncSession,
    *,
    user: User,
    space_id: UUID,
    minimum_role: str = SpaceRole.VIEWER.value,
) -> tuple[Space, str]:
    """Fetch space and enforce minimum effective space role."""
    space = await db.get(Space, space_id)
    if space is None or space.is_archived:
        raise AppError(status_code=404, code="SPACE_NOT_FOUND", message="Space not found.")

    role = await resolve_space_role(db, user=user, space=space)
    if not role_at_least(role, minimum_role):
        raise AppError(
            status_code=403,
            code="SPACE_FORBIDDEN",
            message="You do not have permission for this space operation.",
        )
    assert role is not None
    return space, role


async def resolve_page_access(
    db: AsyncSession, *, user: User, page: Page
) -> PageAccess:
    """Compute effective read, edit, and admin permissions for a page."""
    if page.deleted_at is not None:
        return PageAccess(False, False, False)

    space = await db.get(Space, page.space_id)
    if space is None:
        return PageAccess(False, False, False)

    space_role = await resolve_space_role(db, user=user, space=space)
    if space_role is None:
        return PageAccess(False, False, False)

    if space_role == SpaceRole.SPACE_ADMIN.value:
        return PageAccess(True, True, True)

    is_owner = page.owner_id == user.id
    if page.status == "draft" and not (
        is_owner
        or page.last_edited_by == user.id
        or role_at_least(space_role, SpaceRole.EDITOR.value)
    ):
        return PageAccess(False, False, False)

    base_can_edit = space_role == SpaceRole.EDITOR.value or (
        space_role == SpaceRole.CONTRIBUTOR.value and is_owner
    )

    if not page.is_restricted:
        return PageAccess(
            can_read=True,
            can_edit=base_can_edit,
            can_admin=is_owner and base_can_edit,
        )

    if is_owner:
        return PageAccess(True, base_can_edit, True)

    group_ids = await get_user_group_ids(db, user_id=user.id, workspace_id=page.workspace_id)
    principal_filters = [
        (PageRestriction.principal_type == "user") & (PageRestriction.principal_id == user.id)
    ]
    if group_ids:
        principal_filters.append(
            (PageRestriction.principal_type == "group")
            & (PageRestriction.principal_id.in_(group_ids))
        )

    entries = list(
        (
            await db.scalars(
                select(PageRestriction).where(
                    PageRestriction.page_id == page.id,
                    or_(*principal_filters),
                )
            )
        ).all()
    )
    levels = {e.access_level for e in entries}
    can_edit = "edit" in levels and base_can_edit
    can_read = "read" in levels or "edit" in levels
    return PageAccess(can_read=can_read, can_edit=can_edit, can_admin=False)


async def get_page_with_access(
    db: AsyncSession, *, user: User, page_id: UUID
) -> tuple[Page, PageAccess]:
    """Load non-deleted page and compute user's PageAccess."""
    page = await db.get(Page, page_id)
    if page is None or page.deleted_at is not None:
        raise AppError(status_code=404, code="PAGE_NOT_FOUND", message="Page not found.")
    access = await resolve_page_access(db, user=user, page=page)
    return page, access


async def require_page_read(
    db: AsyncSession, *, user: User, page_id: UUID
) -> tuple[Page, PageAccess]:
    """Ensure user can read page."""
    page, access = await get_page_with_access(db, user=user, page_id=page_id)
    if not access.can_read:
        raise AppError(
            status_code=403,
            code="PAGE_FORBIDDEN",
            message="You do not have access to this page.",
        )
    return page, access


async def require_page_edit(
    db: AsyncSession, *, user: User, page_id: UUID
) -> tuple[Page, PageAccess]:
    """Ensure user can edit page."""
    page, access = await get_page_with_access(db, user=user, page_id=page_id)
    if not access.can_edit:
        raise AppError(
            status_code=403,
            code="PAGE_EDIT_FORBIDDEN",
            message="You do not have permission to edit this page.",
        )
    return page, access


async def require_page_admin(
    db: AsyncSession, *, user: User, page_id: UUID
) -> tuple[Page, PageAccess]:
    """Ensure user can administer or delete page."""
    page, access = await get_page_with_access(db, user=user, page_id=page_id)
    if not access.can_admin:
        raise AppError(
            status_code=403,
            code="PAGE_ADMIN_FORBIDDEN",
            message="Page administration permission is required.",
        )
    return page, access


async def filter_readable_page_ids(
    db: AsyncSession, *, user: User, page_ids: list[UUID]
) -> set[UUID]:
    """Filter candidate page IDs down to pages the user is authorized to read."""
    if not page_ids:
        return set()
    pages = list(
        (
            await db.scalars(
                select(Page).where(Page.id.in_(page_ids), Page.deleted_at.is_(None))
            )
        ).all()
    )
    allowed: set[UUID] = set()
    for page in pages:
        if (await resolve_page_access(db, user=user, page=page)).can_read:
            allowed.add(page.id)
    return allowed


async def verify_space_in_workspace(
    db: AsyncSession, *, space_id: UUID, workspace_id: UUID
) -> Space:
    """Ensure a space exists and belongs strictly to the active tenant workspace."""
    space = await db.get(Space, space_id)
    if space is None or space.workspace_id != workspace_id:
        raise AppError(
            status_code=404,
            code="SPACE_NOT_FOUND",
            message="Space not found in workspace.",
        )
    return space


async def filter_readable_rag_ids(
    db: AsyncSession,
    *,
    user: User,
    resource_ids: list[UUID],
    workspace_id: UUID | None = None,
) -> set[UUID]:
    """Filter candidate page IDs and strictly user-owned private document IDs inside a tenant."""
    if not resource_ids:
        return set()
    page_stmt = select(Page).where(Page.id.in_(resource_ids), Page.deleted_at.is_(None))
    if workspace_id is not None:
        page_stmt = page_stmt.where(Page.workspace_id == workspace_id)
    pages = list((await db.scalars(page_stmt)).all())
    allowed: set[UUID] = set()
    for page in pages:
        if (await resolve_page_access(db, user=user, page=page)).can_read:
            allowed.add(page.id)

    doc_stmt = select(UserDocument.id).where(
        UserDocument.id.in_(resource_ids),
        UserDocument.user_id == user.id,
    )
    if workspace_id is not None:
        doc_stmt = doc_stmt.where(UserDocument.workspace_id == workspace_id)
    owned_docs = list((await db.scalars(doc_stmt)).all())
    allowed.update(owned_docs)
    return allowed
