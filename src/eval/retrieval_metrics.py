"""Pure retrieval evaluation metrics: MRR@k, Recall@k, nDCG@k.

No async, no DB — operates on already-retrieved chunk texts.

Run: python src/eval/retrieval_metrics.py  (runs a quick self-test)
"""

import math
import sys
from pathlib import Path

import structlog

# Ensure repo root is on the path so app imports resolve.
_REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

log = structlog.stdlib.get_logger()


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _chunk_matches(chunk_text: str, keywords: list[str]) -> bool:
    """True if any keyword appears (case-insensitive) in the chunk text."""
    lower = chunk_text.lower()
    return any(kw.lower() in lower for kw in keywords)


def _clipped_k(retrieved_texts: list[str], k: int) -> int:
    return min(k, len(retrieved_texts))


# ------------------------------------------------------------------
# Public metrics
# ------------------------------------------------------------------


def mrr_at_k(
    retrieved_texts: list[str],
    relevant_keywords: list[str],
    k: int = 10,
) -> float:
    """Mean Reciprocal Rank at k.

    A chunk is "relevant" if any keyword from relevant_keywords appears
    (case-insensitive) in the chunk text. MRR = 1/rank of first relevant
    hit in top-k, or 0 if no hit in top-k.

    Edge cases:
    - Empty retrieved_texts → 0.0
    - Empty relevant_keywords → 0.0 (no signal)
    - k larger than len(retrieved_texts) → clipped
    """
    if not retrieved_texts or not relevant_keywords:
        return 0.0

    effective_k = _clipped_k(retrieved_texts, k)
    for rank, text in enumerate(retrieved_texts[:effective_k], start=1):
        if _chunk_matches(text, relevant_keywords):
            return 1.0 / rank
    return 0.0


def recall_at_k(
    retrieved_texts: list[str],
    relevant_keywords: list[str],
    k: int = 10,
) -> float:
    """Recall at k.

    Fraction of relevant_keywords that appear in at least one of the top-k chunks.
    recall = keywords_found_in_top_k / len(relevant_keywords)

    Edge cases:
    - Empty retrieved_texts → 0.0
    - Empty relevant_keywords → 1.0 (vacuously true — no keywords to miss)
    - k larger than len(retrieved_texts) → clipped
    """
    if not relevant_keywords:
        return 1.0
    if not retrieved_texts:
        return 0.0

    effective_k = _clipped_k(retrieved_texts, k)
    top_k_texts = retrieved_texts[:effective_k]

    found = sum(
        1 for kw in relevant_keywords if any(kw.lower() in text.lower() for text in top_k_texts)
    )
    return found / len(relevant_keywords)


def ndcg_at_k(
    retrieved_texts: list[str],
    relevant_keywords: list[str],
    k: int = 10,
) -> float:
    """Normalised Discounted Cumulative Gain at k.

    Binary relevance: chunk is relevant (1) if any keyword matches, else 0.
    DCG  = sum(rel_i / log2(i+1)) for i=1..k
    IDCG = DCG of perfect ranking (all relevant chunks first)
    nDCG = DCG / IDCG. Returns 0.0 if no relevant docs exist.

    Edge cases:
    - Empty retrieved_texts → 0.0
    - Empty relevant_keywords → 0.0 (no signal)
    - k larger than len(retrieved_texts) → clipped
    """
    if not retrieved_texts or not relevant_keywords:
        return 0.0

    effective_k = _clipped_k(retrieved_texts, k)
    relevances = [
        1.0 if _chunk_matches(text, relevant_keywords) else 0.0
        for text in retrieved_texts[:effective_k]
    ]

    dcg = sum(rel / math.log2(rank + 1) for rank, rel in enumerate(relevances, start=1))

    # IDCG: sort best relevances first, limited to effective_k positions
    ideal = sorted(relevances, reverse=True)
    idcg = sum(rel / math.log2(rank + 1) for rank, rel in enumerate(ideal, start=1))

    if idcg == 0.0:
        return 0.0
    return dcg / idcg


def compute_retrieval_metrics(
    retrieved_texts: list[str],
    relevant_keywords: list[str],
    k: int = 10,
) -> dict[str, float]:
    """Compute MRR@k, Recall@k, and nDCG@k and return as a single dict."""
    return {
        "mrr_at_k": mrr_at_k(retrieved_texts, relevant_keywords, k),
        "recall_at_k": recall_at_k(retrieved_texts, relevant_keywords, k),
        "ndcg_at_k": ndcg_at_k(retrieved_texts, relevant_keywords, k),
    }


# ------------------------------------------------------------------
# Quick self-test (python src/eval/retrieval_metrics.py)
# ------------------------------------------------------------------

if __name__ == "__main__":
    _chunks = [
        "Revenue grew 15% driven by cloud segment.",
        "Operating expenses increased due to R&D investment.",
        "Free cash flow reached $4.2 billion this quarter.",
        "No relevant information here about earnings.",
        "Guidance raised for full-year revenue growth.",
    ]
    _keywords = ["revenue", "guidance"]

    metrics = compute_retrieval_metrics(_chunks, _keywords, k=5)
    print("Self-test metrics:")
    for name, value in metrics.items():
        print(f"  {name}: {value:.4f}")

    # Edge case: empty inputs
    assert compute_retrieval_metrics([], _keywords) == {
        "mrr_at_k": 0.0,
        "recall_at_k": 0.0,
        "ndcg_at_k": 0.0,
    }
    assert recall_at_k(_chunks, []) == 1.0
    assert mrr_at_k(_chunks, []) == 0.0
    assert ndcg_at_k(_chunks, []) == 0.0
    print("All edge-case assertions passed.")
