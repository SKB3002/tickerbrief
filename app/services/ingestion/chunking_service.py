"""Chunking service — converts SourceDocument objects into embeddable text chunks.

Responsibilities:
  1. Apply section-aware chunking for filing documents (SEC, BSE/NSE, Companies House).
  2. Apply generic recursive chunking for news and web articles.
  3. Produce ChunkResult objects with content_hash for downstream deduplication.

No async is needed — all operations are CPU-bound string manipulation.
"""

import hashlib
from dataclasses import dataclass, field

import structlog
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.services.data_sources.base import SourceDocument, SourceType

log = structlog.stdlib.get_logger()

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Word-count targets for section-aware chunking.
# Multiply by 1.3 to approximate token count.
_TARGET_WORDS_MIN = 615   # ~800 tokens
_TARGET_WORDS_MAX = 923   # ~1200 tokens
_OVERLAP_WORDS = 100

# Source types treated as structured filings (section-aware path).
_FILING_SOURCE_TYPES: frozenset[SourceType] = frozenset({
    SourceType.SEC_EDGAR,
    SourceType.BSE_NSE,
    SourceType.COMPANIES_HOUSE,
})


# ---------------------------------------------------------------------------
# Output model
# ---------------------------------------------------------------------------


@dataclass
class ChunkResult:
    """One embeddable text passage produced by ChunkingService."""

    text: str
    chunk_index: int
    section_name: str | None
    source_url: str | None
    title: str | None
    filing_date: str | None
    metadata: dict = field(default_factory=dict)
    content_hash: str = field(init=False)

    def __post_init__(self) -> None:
        self.content_hash = hashlib.sha256(self.text.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class ChunkingService:
    """Converts a list of SourceDocument objects into ChunkResult objects."""

    def chunk_documents(self, documents: list[SourceDocument]) -> list[ChunkResult]:
        """Chunk all documents and return a flat list of ChunkResult objects.

        Args:
            documents: Raw documents from any data source.

        Returns:
            Flat list of ChunkResult objects, ordered by document then chunk index.
        """
        results: list[ChunkResult] = []
        for doc in documents:
            chunks = self._chunk_document(doc)
            results.extend(chunks)
        log.debug(
            "chunking_complete",
            document_count=len(documents),
            chunk_count=len(results),
        )
        return results

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _chunk_document(self, doc: SourceDocument) -> list[ChunkResult]:
        """Route a single document to the appropriate chunking strategy."""
        if doc.source_type in _FILING_SOURCE_TYPES:
            raw_chunks = self._chunk_filing(doc.text)
        else:
            raw_chunks = self._chunk_generic(doc.text)

        return [
            ChunkResult(
                text=chunk,
                chunk_index=idx,
                section_name=doc.section_name,
                source_url=doc.source_url,
                title=doc.title,
                filing_date=doc.filing_date,
                metadata=dict(doc.metadata),
            )
            for idx, chunk in enumerate(raw_chunks)
            if chunk.strip()
        ]

    def _chunk_filing(self, text: str) -> list[str]:
        """Section-aware chunking for structured filing text.

        Splits at paragraph boundaries first, then sentence boundaries as
        fallback. Targets 800-1200 tokens (~615-923 words). Prepends the last
        100 words of the previous chunk to the next for contextual overlap.
        """
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        if not paragraphs:
            return []

        chunks: list[str] = []
        current_words: list[str] = []
        prev_tail: list[str] = []

        for para in paragraphs:
            para_words = para.split()

            # If a single paragraph exceeds the max, break it at sentence level.
            if len(para_words) > _TARGET_WORDS_MAX:
                sentences = self._split_sentences(para)
                for sent in sentences:
                    sent_words = sent.split()
                    if len(current_words) + len(sent_words) > _TARGET_WORDS_MAX and current_words:
                        chunks.append(" ".join(prev_tail + current_words))
                        prev_tail = current_words[-_OVERLAP_WORDS:]
                        current_words = []
                    current_words.extend(sent_words)
                continue

            if len(current_words) + len(para_words) > _TARGET_WORDS_MAX and current_words:
                chunks.append(" ".join(prev_tail + current_words))
                prev_tail = current_words[-_OVERLAP_WORDS:]
                current_words = []

            current_words.extend(para_words)

            if len(current_words) >= _TARGET_WORDS_MIN:
                chunks.append(" ".join(prev_tail + current_words))
                prev_tail = current_words[-_OVERLAP_WORDS:]
                current_words = []

        if current_words:
            chunks.append(" ".join(prev_tail + current_words))

        return chunks

    def _chunk_generic(self, text: str) -> list[str]:
        """Generic chunking for news articles and web content via LangChain splitter."""
        splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
        return splitter.split_text(text)

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        """Rudimentary sentence splitter on '. ', '! ', '? ' boundaries."""
        import re
        parts = re.split(r"(?<=[.!?])\s+", text)
        return [p.strip() for p in parts if p.strip()]
