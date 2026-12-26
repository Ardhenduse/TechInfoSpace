"""PostgreSQL pgvector chunk storage table for RAG vectors and Docling attachments.

Revision ID: 0005_pgvector_docling
Revises: 0004_rovo_conversations
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_pgvector_docling"
down_revision: str | Sequence[str] | None = "0004_rovo_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_COL = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    op.create_table(
        "rag_vector_chunks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("collection_name", sa.String(length=128), nullable=False),
        sa.Column("chunk_id", sa.String(length=192), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("space_id", sa.String(length=64), nullable=False),
        sa.Column("page_id", sa.String(length=64), nullable=False),
        sa.Column("page_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("document_type", sa.String(length=32), nullable=False, server_default="page"),
        sa.Column("attachment_id", sa.String(length=64), nullable=True),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("metadata_json", JSON_COL, nullable=False),
        sa.Column("embedding_json", JSON_COL, nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("collection_name", "chunk_id", name="uq_rag_vector_chunks_col_chunk"),
    )
    op.create_index(
        "ix_rag_vector_chunks_collection_name", "rag_vector_chunks", ["collection_name"]
    )
    op.create_index("ix_rag_vector_chunks_workspace_id", "rag_vector_chunks", ["workspace_id"])
    op.create_index("ix_rag_vector_chunks_space_id", "rag_vector_chunks", ["space_id"])
    op.create_index("ix_rag_vector_chunks_page_id", "rag_vector_chunks", ["page_id"])
    op.create_index("ix_rag_vector_chunks_attachment_id", "rag_vector_chunks", ["attachment_id"])

    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE rag_vector_chunks ADD COLUMN embedding vector;")
        op.execute(
            "CREATE INDEX idx_rag_vector_chunks_col_ws ON rag_vector_chunks "
            "(collection_name, workspace_id, space_id);"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS idx_rag_vector_chunks_col_ws;")
    op.drop_index("ix_rag_vector_chunks_attachment_id", table_name="rag_vector_chunks")
    op.drop_index("ix_rag_vector_chunks_page_id", table_name="rag_vector_chunks")
    op.drop_index("ix_rag_vector_chunks_space_id", table_name="rag_vector_chunks")
    op.drop_index("ix_rag_vector_chunks_workspace_id", table_name="rag_vector_chunks")
    op.drop_index("ix_rag_vector_chunks_collection_name", table_name="rag_vector_chunks")
    op.drop_table("rag_vector_chunks")
