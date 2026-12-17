"""Structure-aware semantic Markdown chunker preserving code blocks, tables, and headings."""

from dataclasses import dataclass

from ai_engine.rag.ingestion.markdown_parser import (
    MarkdownBlock,
    estimate_tokens,
    parse_markdown_blocks,
)


@dataclass(frozen=True)
class ChunkConfig:
    """Configurable token bounds for semantic Markdown chunking."""

    target_tokens: int = 650
    min_tokens: int = 80
    max_tokens: int = 1000
    overlap_tokens: int = 100


@dataclass(frozen=True)
class DocumentChunk:
    """Self-contained semantic chunk ready for embedding and vector indexing."""

    chunk_id: str
    chunk_index: int
    text: str
    raw_text: str
    section_title: str
    heading_path: str
    token_count: int


def _split_oversized_block(block: MarkdownBlock, max_tokens: int) -> list[MarkdownBlock]:
    """Split a single oversized block cleanly along line boundaries."""
    if block.approx_tokens <= max_tokens:
        return [block]

    lines = block.text.splitlines()
    pieces: list[MarkdownBlock] = []
    current_lines: list[str] = []
    current_tokens = 0
    is_code = block.block_type == "code"
    fence_header = lines[0] if is_code and lines and lines[0].startswith("```") else ""

    for line in lines:
        line_tokens = estimate_tokens(line)
        if current_lines and current_tokens + line_tokens > max_tokens:
            body = "\n".join(current_lines)
            if is_code and fence_header and not body.endswith("```"):
                body = f"{body}\n```"
            pieces.append(
                MarkdownBlock(
                    block_type=block.block_type,
                    text=body,
                    section_title=block.section_title,
                    heading_path=block.heading_path,
                    approx_tokens=estimate_tokens(body),
                )
            )
            current_lines = [fence_header] if (is_code and fence_header) else []
            current_tokens = estimate_tokens(fence_header) if current_lines else 0

        current_lines.append(line)
        current_tokens += line_tokens

    if current_lines:
        body = "\n".join(current_lines)
        pieces.append(
            MarkdownBlock(
                block_type=block.block_type,
                text=body,
                section_title=block.section_title,
                heading_path=block.heading_path,
                approx_tokens=estimate_tokens(body),
            )
        )
    return pieces


def _tail_overlap_blocks(blocks: list[MarkdownBlock], overlap_tokens: int) -> list[MarkdownBlock]:
    """Take trailing non-heading blocks up to overlap_tokens for section continuity."""
    if overlap_tokens <= 0:
        return []
    selected: list[MarkdownBlock] = []
    acc = 0
    for block in reversed(blocks):
        if block.block_type == "heading":
            continue
        if acc >= overlap_tokens:
            break
        selected.append(block)
        acc += block.approx_tokens
    return list(reversed(selected))


def chunk_markdown(
    *,
    index_version: str,
    page_id: str,
    page_version: int,
    page_title: str,
    markdown_text: str,
    config: ChunkConfig | None = None,
) -> list[DocumentChunk]:
    """Split Markdown into structure-aware chunks preserving headings, tables, and code."""
    cfg = config or ChunkConfig()
    raw_blocks = parse_markdown_blocks(markdown_text, page_title=page_title)
    if not raw_blocks:
        return []

    blocks: list[MarkdownBlock] = []
    for block in raw_blocks:
        blocks.extend(_split_oversized_block(block, cfg.max_tokens))

    raw_chunks: list[tuple[str, str, str]] = []  # (raw_text, section_title, heading_path)
    buf: list[MarkdownBlock] = []
    buf_tokens = 0
    active_section = blocks[0].section_title
    active_heading_path = blocks[0].heading_path

    def flush_buffer() -> None:
        nonlocal buf, buf_tokens
        if not buf:
            return
        joined = "\n\n".join(b.text for b in buf).strip()
        if joined:
            raw_chunks.append((joined, active_section, active_heading_path))
        buf = []
        buf_tokens = 0

    for block in blocks:
        section_changed = block.heading_path != active_heading_path

        # Start a new chunk on major heading transition once minimum chunk size is met.
        if section_changed and buf_tokens >= cfg.min_tokens:
            flush_buffer()
            active_section = block.section_title
            active_heading_path = block.heading_path
        elif section_changed and not buf:
            active_section = block.section_title
            active_heading_path = block.heading_path

        would_exceed = buf and (buf_tokens + block.approx_tokens > cfg.target_tokens)
        is_atomic_large = block.block_type in ("code", "table") and (
            buf_tokens + block.approx_tokens > cfg.max_tokens
        )

        if would_exceed or is_atomic_large:
            prev_buf = list(buf)
            flush_buffer()
            if not section_changed:
                overlap = _tail_overlap_blocks(prev_buf, cfg.overlap_tokens)
                buf.extend(overlap)
                buf_tokens = sum(b.approx_tokens for b in buf)
            active_section = block.section_title
            active_heading_path = block.heading_path

        buf.append(block)
        buf_tokens += block.approx_tokens

    flush_buffer()

    # Merge tiny trailing chunk into predecessor if combined size stays under max_tokens
    if len(raw_chunks) >= 2 and estimate_tokens(raw_chunks[-1][0]) < cfg.min_tokens:
        last_text, _, _ = raw_chunks[-1]
        prev_text, prev_sec, prev_path = raw_chunks[-2]
        if estimate_tokens(prev_text) + estimate_tokens(last_text) <= cfg.max_tokens:
            raw_chunks[-2] = (f"{prev_text}\n\n{last_text}", prev_sec, prev_path)
            raw_chunks.pop()

    results: list[DocumentChunk] = []
    for idx, (raw_text, sec_title, h_path) in enumerate(raw_chunks):
        contextual_text = f"[Page: {page_title} | Section: {h_path}]\n{raw_text}"
        chunk_id = f"{index_version}:{page_id}:{page_version}:{idx}"
        results.append(
            DocumentChunk(
                chunk_id=chunk_id,
                chunk_index=idx,
                text=contextual_text,
                raw_text=raw_text,
                section_title=sec_title,
                heading_path=h_path,
                token_count=estimate_tokens(contextual_text),
            )
        )
    return results
