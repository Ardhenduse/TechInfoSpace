"""Structure-aware Markdown parser using markdown-it-py AST tokens."""

import re
from dataclasses import dataclass

from markdown_it import MarkdownIt


@dataclass(frozen=True)
class MarkdownBlock:
    """Logical Markdown block annotated with its heading hierarchy."""

    block_type: str  # heading | paragraph | list | table | code | blockquote
    text: str
    section_title: str
    heading_path: str
    approx_tokens: int


_WHITESPACE_RE = re.compile(r"[ \t]+")


def estimate_tokens(text: str) -> int:
    """Fast deterministic token approximation (~4 chars per token or word-based)."""
    if not text:
        return 0
    words = len(text.split())
    char_est = max(1, len(text) // 4)
    return max(words, char_est)


def normalize_text(text: str) -> str:
    """Normalize line endings and collapse excessive blank lines."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _extract_inline_text(token) -> str:
    """Flatten inline token children cleanly."""
    if not getattr(token, "children", None):
        return token.content or ""
    parts: list[str] = []
    for child in token.children:
        if child.type in ("text", "code_inline", "html_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append("\n")
    return "".join(parts)


def parse_markdown_blocks(markdown_text: str, page_title: str = "") -> list[MarkdownBlock]:
    """Parse Markdown into structured blocks while preserving heading ancestry."""
    normalized = normalize_text(markdown_text)
    if not normalized:
        return []

    md = MarkdownIt("commonmark", {"breaks": False}).enable("table")
    tokens = md.parse(normalized)
    lines = normalized.splitlines()

    heading_stack: list[tuple[int, str]] = []
    blocks: list[MarkdownBlock] = []

    def current_ancestry() -> tuple[str, str]:
        if not heading_stack:
            root = page_title or "Overview"
            return root, root
        path_parts = [page_title] if page_title else []
        path_parts.extend(title for _, title in heading_stack)
        return heading_stack[-1][1], " > ".join(path_parts)

    def slice_source(token) -> str:
        if token.map and len(token.map) == 2:
            start, end = token.map
            return "\n".join(lines[start:end]).strip()
        return (token.content or "").strip()

    i = 0
    while i < len(tokens):
        tok = tokens[i]

        if tok.type == "heading_open":
            level = int(tok.tag[1:]) if len(tok.tag) > 1 and tok.tag[1:].isdigit() else 1
            inline_tok = tokens[i + 1] if i + 1 < len(tokens) else None
            heading_text = _extract_inline_text(inline_tok).strip() if inline_tok else ""
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            if heading_text:
                heading_stack.append((level, heading_text))
            sec_title, h_path = current_ancestry()
            raw_heading = slice_source(tok) or f"{'#' * level} {heading_text}"
            blocks.append(
                MarkdownBlock(
                    block_type="heading",
                    text=raw_heading,
                    section_title=sec_title,
                    heading_path=h_path,
                    approx_tokens=estimate_tokens(raw_heading),
                )
            )
            i += 3
            continue

        if tok.type in ("fence", "code_block"):
            sec_title, h_path = current_ancestry()
            raw_code = slice_source(tok) or tok.content.strip()
            blocks.append(
                MarkdownBlock(
                    block_type="code",
                    text=raw_code,
                    section_title=sec_title,
                    heading_path=h_path,
                    approx_tokens=estimate_tokens(raw_code),
                )
            )
            i += 1
            continue

        if tok.type in ("table_open", "bullet_list_open", "ordered_list_open", "blockquote_open"):
            close_type = tok.type.replace("_open", "_close")
            depth = 1
            j = i + 1
            while j < len(tokens) and depth > 0:
                if tokens[j].type == tok.type:
                    depth += 1
                elif tokens[j].type == close_type:
                    depth -= 1
                j += 1

            raw_block = slice_source(tok)
            if raw_block:
                btype = (
                    "table"
                    if tok.type == "table_open"
                    else "blockquote"
                    if tok.type == "blockquote_open"
                    else "list"
                )
                sec_title, h_path = current_ancestry()
                blocks.append(
                    MarkdownBlock(
                        block_type=btype,
                        text=raw_block,
                        section_title=sec_title,
                        heading_path=h_path,
                        approx_tokens=estimate_tokens(raw_block),
                    )
                )
            i = j
            continue

        if tok.type == "paragraph_open":
            inline_tok = tokens[i + 1] if i + 1 < len(tokens) else None
            text = _extract_inline_text(inline_tok).strip() if inline_tok else ""
            if text:
                sec_title, h_path = current_ancestry()
                blocks.append(
                    MarkdownBlock(
                        block_type="paragraph",
                        text=text,
                        section_title=sec_title,
                        heading_path=h_path,
                        approx_tokens=estimate_tokens(text),
                    )
                )
            i += 3
            continue

        i += 1

    return blocks


def extract_plaintext_for_fts(markdown_text: str, page_title: str = "") -> str:
    """Convert Markdown into clean searchable plaintext for keyword/BM25 indexing."""
    blocks = parse_markdown_blocks(markdown_text, page_title=page_title)
    parts = [re.sub(r"^[#>\-*`\s]+", "", b.text).strip() for b in blocks]
    joined = "\n".join(p for p in parts if p)
    return _WHITESPACE_RE.sub(" ", joined).strip()
