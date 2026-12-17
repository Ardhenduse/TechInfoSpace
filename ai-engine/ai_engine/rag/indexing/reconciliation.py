"""Periodic index reconciliation comparing PostgreSQL pages against page_index_state."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Uuid, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class ReconciliationReport:
    """Summary of index drift repairs queued into outbox_events."""

    queued_upserts: int
    queued_deletes: int


class ReconciliationService:
    """Detects missed or stale pages and schedules idempotent outbox repair jobs."""

    async def reconcile(
        self, db: AsyncSession, *, workspace_id: UUID | None = None
    ) -> ReconciliationReport:
        ws_filter = "AND p.workspace_id = :wid" if workspace_id is not None else ""
        bind_ws = [bindparam("wid", type_=Uuid(as_uuid=True))] if workspace_id is not None else []
        params: dict[str, object] = {"wid": workspace_id} if workspace_id is not None else {}

        # 1. Published pages missing from index or whose content hash drifted
        stale_stmt = text(
            f"""
            SELECT p.id, p.workspace_id, p.space_id, p.version, p.current_content_hash,
                   p.storage_rel_path
            FROM pages p
            LEFT JOIN page_index_state s ON s.page_id = p.id
            WHERE p.deleted_at IS NULL
              AND p.status = 'published'
              {ws_filter}
              AND (
                s.page_id IS NULL
                OR s.status != 'indexed'
                OR s.indexed_content_hash != p.current_content_hash
              )
            """
        ).bindparams(*bind_ws)
        stale_rows = (await db.execute(stale_stmt, params)).all()

        # 2. Deleted or unpublished pages that still have indexed state
        orphan_stmt = text(
            f"""
            SELECT p.id, p.workspace_id
            FROM pages p
            JOIN page_index_state s ON s.page_id = p.id
            WHERE s.status = 'indexed'
              {ws_filter}
              AND (p.deleted_at IS NOT NULL OR p.status != 'published')
            """
        ).bindparams(*bind_ws)
        orphan_rows = (await db.execute(orphan_stmt, params)).all()

        now = datetime.now(UTC)
        insert_stmt = text(
            "INSERT INTO outbox_events "
            "(id, aggregate_type, aggregate_id, workspace_id, event_type, payload, "
            "idempotency_key, status, attempts, max_attempts, next_retry_at, created_at) "
            "VALUES (:id, 'page', :aid, :wid, :etype, :payload, :ikey, "
            "'pending', 0, 5, :now, :now) "
            "ON CONFLICT (idempotency_key) DO NOTHING"
        ).bindparams(
            bindparam("id", type_=Uuid(as_uuid=True)),
            bindparam("aid", type_=Uuid(as_uuid=True)),
            bindparam("wid", type_=Uuid(as_uuid=True)),
            bindparam("now", type_=DateTime(timezone=True)),
        )

        queued_upserts = 0
        for row in stale_rows:
            pid = row.id if isinstance(row.id, UUID) else UUID(str(row.id))
            wid = (
                row.workspace_id
                if isinstance(row.workspace_id, UUID)
                else UUID(str(row.workspace_id))
            )
            ikey = f"reconcile:upsert:{pid}:v{row.version}:{str(row.current_content_hash)[:12]}"
            res = await db.execute(
                insert_stmt,
                {
                    "id": uuid4(),
                    "aid": pid,
                    "wid": wid,
                    "etype": "page.upserted",
                    "payload": json.dumps({"page_id": str(pid), "force": True}),
                    "ikey": ikey,
                    "now": now,
                },
            )
            if (res.rowcount or 0) > 0:
                queued_upserts += 1

        queued_deletes = 0
        for row in orphan_rows:
            pid = row.id if isinstance(row.id, UUID) else UUID(str(row.id))
            wid = (
                row.workspace_id
                if isinstance(row.workspace_id, UUID)
                else UUID(str(row.workspace_id))
            )
            ikey = f"reconcile:delete:{pid}"
            res = await db.execute(
                insert_stmt,
                {
                    "id": uuid4(),
                    "aid": pid,
                    "wid": wid,
                    "etype": "page.deleted",
                    "payload": json.dumps({"page_id": str(pid)}),
                    "ikey": ikey,
                    "now": now,
                },
            )
            if (res.rowcount or 0) > 0:
                queued_deletes += 1

        return ReconciliationReport(queued_upserts=queued_upserts, queued_deletes=queued_deletes)
