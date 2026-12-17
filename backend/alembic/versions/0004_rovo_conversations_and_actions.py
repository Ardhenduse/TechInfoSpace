"""Rovo AI conversations, messages, and pending action confirmations.

Revision ID: 0004_rovo_conversations
Revises: 0003_rag_index_state_and_fts
Create Date: 2026-12-17
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_rovo_conversations"
down_revision: Union[str, Sequence[str], None] = "0003_rag_index_state_and_fts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON_COL = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "rovo_conversations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workspace_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=255), nullable=False, server_default="New conversation"),
        sa.Column(
            "context_page_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_rovo_conversations_workspace_id", "rovo_conversations", ["workspace_id"])
    op.create_index("ix_rovo_conversations_user_id", "rovo_conversations", ["user_id"])

    op.create_table(
        "rovo_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("rovo_conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citations", JSON_COL, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("agent_trace", JSON_COL, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("model_name", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="completed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_rovo_messages_conversation_id", "rovo_messages", ["conversation_id"])

    op.create_table(
        "rovo_pending_actions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("action_type", sa.String(length=32), nullable=False),
        sa.Column("target_page_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("payload", JSON_COL, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("diff_preview", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_rovo_pending_actions_user_id", "rovo_pending_actions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_rovo_pending_actions_user_id", table_name="rovo_pending_actions")
    op.drop_table("rovo_pending_actions")
    op.drop_index("ix_rovo_messages_conversation_id", table_name="rovo_messages")
    op.drop_table("rovo_messages")
    op.drop_index("ix_rovo_conversations_user_id", table_name="rovo_conversations")
    op.drop_index("ix_rovo_conversations_workspace_id", table_name="rovo_conversations")
    op.drop_table("rovo_conversations")
