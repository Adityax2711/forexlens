"""Retrieval for RAG: BM25 over document chunks held in the database.

Deliberately dependency-free and deterministic. The `Retriever` interface lets
a vector store (e.g. pgvector + embeddings) replace it later without touching
the assistant.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import DocumentChunk, FinancialDocument

STOPWORDS = frozenset(
    "a an and are as at be but by can do does for from how i if in into is it its me my of on or our so that the "
    "their them there these this to was we what when where which who why will with you your should would could "
    "about tell explain please".split()
)
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def tokenize(text: str) -> list[str]:
    out = []
    for w in _WORD.findall(text.lower()):
        if w in STOPWORDS:
            continue
        for suffix in ("ing", "es", "s"):
            if len(w) > len(suffix) + 3 and w.endswith(suffix):
                w = w[: -len(suffix)]
                break
        out.append(w)
    return out


@dataclass
class Hit:
    chunk: DocumentChunk
    document: FinancialDocument
    score: float


class Retriever:
    k1, b = 1.5, 0.75

    def __init__(self, db: Session):
        rows = db.execute(
            select(DocumentChunk, FinancialDocument)
            .join(FinancialDocument, DocumentChunk.document_id == FinancialDocument.id)
            .options(joinedload(DocumentChunk.document))
        ).all()
        self.items = [(c, d, tokenize(f"{d.title} {c.heading or ''} {c.content}")) for c, d in rows]
        self.n = len(self.items)
        self.avg_len = (sum(len(t) for _, _, t in self.items) / self.n) if self.n else 0
        self.df: Counter[str] = Counter()
        for _, _, toks in self.items:
            self.df.update(set(toks))

    def search(self, query: str, k: int = 4, min_coverage: float = 0.34) -> list[Hit]:
        q = list(dict.fromkeys(tokenize(query)))
        if not q or not self.n:
            return []
        hits: list[Hit] = []
        for chunk, doc, toks in self.items:
            tf = Counter(toks)
            matched = [t for t in q if tf[t] > 0]
            if len(matched) / len(q) < min_coverage:
                continue  # too little of the question is covered: do not pretend to be grounded
            score = 0.0
            for t in matched:
                idf = math.log(1 + (self.n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                f = tf[t]
                score += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(toks) / self.avg_len))
            hits.append(Hit(chunk, doc, score))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:k]
