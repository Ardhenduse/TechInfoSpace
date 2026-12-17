"""Tests for structure-aware Markdown parsing and semantic chunking."""

from ai_engine.rag.ingestion.chunker import ChunkConfig, chunk_markdown
from ai_engine.rag.ingestion.markdown_parser import extract_plaintext_for_fts


def test_chunker_preserves_headings_code_blocks_and_tables() -> None:
    md = """# Billing Architecture

This service processes invoices asynchronously.

## Database Table

| Column | Type | Notes |
| --- | --- | --- |
| id | uuid | primary key |
| total | numeric | amount in cents |

## Worker Loop

```python
async def process_invoice(invoice_id: str) -> None:
    # Keep entire function inside one chunk
    print(invoice_id)
```

Trailing summary paragraph explaining retry guarantees.
"""
    chunks = chunk_markdown(
        index_version="v1_test",
        page_id="page-1",
        page_version=3,
        page_title="Billing Architecture",
        markdown_text=md,
        config=ChunkConfig(target_tokens=120, min_tokens=20, max_tokens=400, overlap_tokens=20),
    )

    assert len(chunks) >= 1
    assert chunks[0].chunk_id == "v1_test:page-1:3:0"
    joined_all = "\n".join(c.text for c in chunks)
    assert "[Page: Billing Architecture | Section:" in joined_all
    assert "async def process_invoice" in joined_all
    assert "| Column | Type | Notes |" in joined_all

    # Verify code block was not split across two chunks
    code_chunks = [c for c in chunks if "async def process_invoice" in c.raw_text]
    assert len(code_chunks) == 1
    assert "print(invoice_id)" in code_chunks[0].raw_text

    fts = extract_plaintext_for_fts(md, page_title="Billing Architecture")
    assert "processes invoices asynchronously" in fts
