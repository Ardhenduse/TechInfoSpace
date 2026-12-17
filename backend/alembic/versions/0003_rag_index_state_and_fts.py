"""RAG index versions, page index state, and FTS search documents.

Revision ID: 0003_rag_index_state_and_fts
Revises: 0002_confluence_core_and_outbox
Create Date: 2026-12-17
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_rag_index_state_and_fts"
down_revision: Union[str, Sequence[str], None] = "0002_confluence_core_and_outbox"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rag_index_versions",
        sa.Column("index_version", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("embedding_model", sa.String(length=128), nullable=False),
        sa.Column("embedding_dim", sa.Integer(), nullable=False),
        sa.Column("chroma_collection", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("document_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "page_index_state",
        sa.Column(
            "page_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pages.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "index_version",
            sa.String(length=64),
            sa.ForeignKey("rag_index_versions.index_version"),
            nullable=False,
        ),
        sa.Column("indexed_version", sa.Integer(), nullable=False),
        sa.Column("indexed_content_hash", sa.String(length=64), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="indexed"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "page_search_documents",
        sa.Column(
            "page_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("pages.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("space_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_page_search_documents_workspace_id", "page_search_documents", ["workspace_id"])
    op.create_index("ix_page_search_documents_space_id", "page_search_documents", ["space_id"])

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE UNIQUE INDEX uq_rag_index_versions_single_active
              ON rag_index_versions (is_active)
              WHERE is_active = TRUE;
            """
        )
        op.execute(
            """
            ALTER TABLE page_search_documents
              ADD COLUMN search_tsv tsvector
              GENERATED ALWAYS AS (
                setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
                setweight(to_tsvector('english', coalesce(normalized_text, '')), 'C')
              ) STORED;
            """
        )
        op.execute(
            """
            CREATE INDEX idx_page_search_tsv
              ON page_search_documents USING GIN (search_tsv);
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS idx_page_search_tsv;")
        op.execute("DROP INDEX IF EXISTS uq_rag_index_versions_single_active;")

    op.drop_index("ix_page_search_documents_space_id", table_name="page_search_documents")
    op.drop_index("ix_page_search_documents_workspace_id", table_name="page_search_documents")
    op.drop_table("page_search_documents")
    op.drop_table("page_index_state")
    op.drop_table("rag_index_versions")
