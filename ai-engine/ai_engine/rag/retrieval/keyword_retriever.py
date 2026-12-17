"""PostgreSQL Full-Text Search and BM25 Okapi keyword retriever."""

import math
import re
from collections import Counter
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Uuid, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")


def _tokenize(text_val: str) -> list[str]:
    return [tok.lower() for tok in _TOKEN_RE.findall(text_val)]


@dataclass(frozen=True)
class KeywordCandidate:
    """Lexical search match at the page level."""

    page_id: UUID
    space_id: UUID
    page_title: str
    snippet: str
    score: float
    exact_phrase_match: bool = False


class KeywordRetriever:
    """Combines PostgreSQL FTS / SQL candidate fetch with BM25 Okapi + exact-phrase scoring."""

    def __init__(self, *, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b

    async def search(
        self,
        db: AsyncSession,
        *,
        query: str,
        workspace_id: UUID,
        space_id: UUID | None = None,
        top_k: int = 40,
        exact_phrase: bool = False,
    ) -> list[KeywordCandidate]:
        """Retrieve and score matching pages via FTS (PostgreSQL) and BM25 Okapi."""
        cleaned = query.strip()
        if not cleaned:
            return []

        dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
        space_clause = "AND d.space_id = :sid" if space_id is not None else ""
        params: dict[str, object] = {"wid": workspace_id}
        if space_id is not None:
            params["sid"] = space_id

        if dialect == "postgresql":
            params["q"] = cleaned
            params["limit"] = max(top_k * 2, 60)
            stmt = text(
                f"""
                SELECT d.page_id, d.space_id, d.title, d.normalized_text,
                       ts_rank_cd(d.search_tsv, websearch_to_tsquery('english', :q)) AS fts_rank
                FROM page_search_documents d
                JOIN pages p ON p.id = d.page_id
                WHERE d.workspace_id = :wid
                  {space_clause}
                  AND p.deleted_at IS NULL
                  AND p.status = 'published'
                  AND (
                    d.search_tsv @@ websearch_to_tsquery('english', :q)
                    OR d.title ILIKE '%' || :q || '%'
                  )
                ORDER BY fts_rank DESC
                LIMIT :limit
                """
            ).bindparams(
                bindparam("wid", type_=Uuid(as_uuid=True)),
                *(
                    [bindparam("sid", type_=Uuid(as_uuid=True))]
                    if space_id is not None
                    else []
                ),
            )
            rows = (await db.execute(stmt, params)).all()
        else:
            stmt = text(
                f"""
                SELECT d.page_id, d.space_id, d.title, d.normalized_text, 0.0 AS fts_rank
                FROM page_search_documents d
                JOIN pages p ON p.id = d.page_id
                WHERE d.workspace_id = :wid
                  {space_clause}
                  AND p.deleted_at IS NULL
                  AND p.status = 'published'
                """
            ).bindparams(
                bindparam("wid", type_=Uuid(as_uuid=True)),
                *(
                    [bindparam("sid", type_=Uuid(as_uuid=True))]
                    if space_id is not None
                    else []
                ),
            )
            rows = (await db.execute(stmt, params)).all()

        if not rows:
            return []

        query_terms = _tokenize(cleaned)
        if not query_terms:
            return []

        docs_tokens: list[list[str]] = []
        for r in rows:
            # Weight title tokens 3x in BM25 representation
            title_toks = _tokenize(str(r.title)) * 3
            body_toks = _tokenize(str(r.normalized_text))
            docs_tokens.append(title_toks + body_toks)

        n_docs = len(docs_tokens)
        avg_dl = sum(len(d) for d in docs_tokens) / max(1, n_docs)

        df: Counter[str] = Counter()
        for doc_toks in docs_tokens:
            for term in set(doc_toks):
                df[term] += 1

        lowered_query = cleaned.lower()
        scored: list[KeywordCandidate] = []
        for row, doc_toks in zip(rows, docs_tokens, strict=True):
            tf = Counter(doc_toks)
            dl = len(doc_toks)
            bm25_score = 0.0
            for q_term in query_terms:
                freq = tf.get(q_term, 0)
                if freq == 0:
                    continue
                doc_freq = df.get(q_term, 0)
                idf = math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / max(1.0, avg_dl)))
                bm25_score += idf * ((freq * (self.k1 + 1.0)) / max(1e-9, denom))

            title_str = str(row.title)
            body_str = str(row.normalized_text)
            phrase_hit = (
                lowered_query in title_str.lower() or lowered_query in body_str.lower()
            )
            if exact_phrase and not phrase_hit:
                continue

            fts_bonus = float(getattr(row, "fts_rank", 0.0) or 0.0)
            phrase_bonus = 2.0 if phrase_hit else 0.0
            total_score = bm25_score + fts_bonus + phrase_bonus
            if total_score <= 0.0:
                continue

            pid = row.page_id if isinstance(row.page_id, UUID) else UUID(str(row.page_id))
            sid = row.space_id if isinstance(row.space_id, UUID) else UUID(str(row.space_id))
            scored.append(
                KeywordCandidate(
                    page_id=pid,
                    space_id=sid,
                    page_title=title_str,
                    snippet=body_str[:400] if body_str else title_str,
                    score=total_score,
                    exact_phrase_match=phrase_hit,
                )
            )

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:top_k]
