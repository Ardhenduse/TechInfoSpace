"""Space management, permissions, and hierarchical page tree services."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.permissions import SpaceRole, WorkspaceRole
from app.database.models.page import Page
from app.database.models.space import Space, SpacePermission
from app.database.models.user import User
from app.schemas.space import (
    SpaceCreateRequest,
    SpacePermissionResponse,
    SpacePermissionsUpdateRequest,
    SpaceResponse,
    SpaceTreeNode,
    SpaceUpdateRequest,
)
from app.services.acl_service import (
    require_space_role,
    require_workspace_role,
    resolve_page_access,
    resolve_space_role,
)
from app.services.audit_service import record_audit
from app.services.outbox_service import enqueue_outbox_event


async def list_spaces(
    db: AsyncSession, *, user: User, workspace_id: UUID
) -> list[SpaceResponse]:
    """List spaces visible to the user inside a workspace."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    spaces = list(
        (
            await db.scalars(
                select(Space)
                .where(Space.workspace_id == workspace_id, Space.is_archived.is_(False))
                .order_by(Space.name.asc())
            )
        ).all()
    )
    visible: list[SpaceResponse] = []
    for space in spaces:
        role = await resolve_space_role(db, user=user, space=space)
        if role is not None:
            visible.append(
                SpaceResponse.model_validate(space).model_copy(update={"my_role": role})
            )
    return visible


async def create_space(
    db: AsyncSession,
    *,
    user: User,
    payload: SpaceCreateRequest,
    ip_address: str | None = None,
) -> SpaceResponse:
    """Create a new Confluence space (Editor+ in workspace required)."""
    await require_workspace_role(
        db,
        user=user,
        workspace_id=payload.workspace_id,
        minimum_role=WorkspaceRole.EDITOR.value,
    )
    normalized_key = payload.key.upper().strip()
    existing = await db.scalar(
        select(Space).where(
            Space.workspace_id == payload.workspace_id, Space.key == normalized_key
        )
    )
    if existing is not None:
        raise AppError(
            status_code=409,
            code="SPACE_KEY_EXISTS",
            message=f"Space key '{normalized_key}' already exists in this workspace.",
        )

    space = Space(
        workspace_id=payload.workspace_id,
        key=normalized_key,
        name=payload.name.strip(),
        description=payload.description,
        icon=payload.icon,
        is_private=payload.is_private,
        created_by=user.id,
    )
    db.add(space)
    await db.flush()

    db.add(
        SpacePermission(
            space_id=space.id,
            principal_type="user",
            principal_id=user.id,
            role=SpaceRole.SPACE_ADMIN.value,
        )
    )
    await record_audit(
        db,
        workspace_id=space.workspace_id,
        actor_id=user.id,
        action="space.create",
        resource_type="space",
        resource_id=space.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(space)
    return SpaceResponse.model_validate(space).model_copy(
        update={"my_role": SpaceRole.SPACE_ADMIN.value}
    )


async def get_space(db: AsyncSession, *, user: User, space_id: UUID) -> SpaceResponse:
    """Retrieve space details if accessible."""
    space, role = await require_space_role(db, user=user, space_id=space_id)
    return SpaceResponse.model_validate(space).model_copy(update={"my_role": role})


async def update_space(
    db: AsyncSession,
    *,
    user: User,
    space_id: UUID,
    payload: SpaceUpdateRequest,
    ip_address: str | None = None,
) -> SpaceResponse:
    """Update space metadata or archive state (Space Admin required)."""
    space, role = await require_space_role(
        db, user=user, space_id=space_id, minimum_role=SpaceRole.SPACE_ADMIN.value
    )
    if payload.name is not None:
        space.name = payload.name.strip()
    if payload.description is not None:
        space.description = payload.description
    if payload.icon is not None:
        space.icon = payload.icon
    if payload.is_private is not None:
        space.is_private = payload.is_private
    if payload.is_archived is not None:
        space.is_archived = payload.is_archived

    await record_audit(
        db,
        workspace_id=space.workspace_id,
        actor_id=user.id,
        action="space.update",
        resource_type="space",
        resource_id=space.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(space)
    return SpaceResponse.model_validate(space).model_copy(update={"my_role": role})


async def list_space_permissions(
    db: AsyncSession, *, user: User, space_id: UUID
) -> list[SpacePermissionResponse]:
    """List explicit permissions configured on a space."""
    await require_space_role(
        db, user=user, space_id=space_id, minimum_role=SpaceRole.SPACE_ADMIN.value
    )
    rows = list(
        (
            await db.scalars(
                select(SpacePermission).where(SpacePermission.space_id == space_id)
            )
        ).all()
    )
    return [SpacePermissionResponse.model_validate(row) for row in rows]


async def update_space_permissions(
    db: AsyncSession,
    *,
    user: User,
    space_id: UUID,
    payload: SpacePermissionsUpdateRequest,
    ip_address: str | None = None,
) -> list[SpacePermissionResponse]:
    """Replace explicit permissions on a space and emit ACL outbox event."""
    space, _ = await require_space_role(
        db, user=user, space_id=space_id, minimum_role=SpaceRole.SPACE_ADMIN.value
    )
    await db.execute(delete(SpacePermission).where(SpacePermission.space_id == space_id))

    created: list[SpacePermission] = []
    for entry in payload.permissions:
        row = SpacePermission(
            space_id=space_id,
            principal_type=entry.principal_type,
            principal_id=entry.principal_id,
            role=entry.role.value,
        )
        db.add(row)
        created.append(row)

    await enqueue_outbox_event(
        db,
        aggregate_type="space",
        aggregate_id=space.id,
        workspace_id=space.workspace_id,
        event_type="acl.updated",
        payload={"space_id": str(space.id)},
    )
    await record_audit(
        db,
        workspace_id=space.workspace_id,
        actor_id=user.id,
        action="space.permissions_update",
        resource_type="space",
        resource_id=space.id,
        metadata={"count": len(created)},
        ip_address=ip_address,
    )
    await db.commit()
    for row in created:
        await db.refresh(row)
    return [SpacePermissionResponse.model_validate(row) for row in created]


async def get_space_page_tree(
    db: AsyncSession, *, user: User, space_id: UUID
) -> list[SpaceTreeNode]:
    """Return nested page tree filtered by effective user read permissions."""
    await require_space_role(db, user=user, space_id=space_id)
    pages = list(
        (
            await db.scalars(
                select(Page)
                .where(
                    Page.space_id == space_id,
                    Page.deleted_at.is_(None),
                    Page.status != "archived",
                )
                .order_by(Page.depth.asc(), Page.sort_order.asc(), Page.created_at.asc())
            )
        ).all()
    )

    nodes_by_id: dict[UUID, SpaceTreeNode] = {}
    roots: list[SpaceTreeNode] = []

    for page in pages:
        access = await resolve_page_access(db, user=user, page=page)
        if not access.can_read:
            continue
        nodes_by_id[page.id] = SpaceTreeNode(
            id=page.id,
            parent_id=page.parent_id,
            title=page.title,
            slug=page.slug,
            status=page.status,
            depth=page.depth,
            sort_order=page.sort_order,
            is_restricted=page.is_restricted,
        )

    for node in nodes_by_id.values():
        if node.parent_id and node.parent_id in nodes_by_id:
            nodes_by_id[node.parent_id].children.append(node)
        else:
            roots.append(node)

    return roots
