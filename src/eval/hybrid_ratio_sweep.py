"""Sweep BM25:dense weight ratio across [0.0, 0.1, ..., 1.0] x [1.0, ..., 0.0].
Measures MRR@10 on src/eval/golden_set_queries.json (create a small seed file if absent).
Writes winning ratio to configs/hybrid_search.yaml.

Run: python src/eval/hybrid_ratio_sweep.py
"""

import asyncio
import json
import sys
from pathlib import Path

import yaml  # noqa: E402

# Ensure repo root is on the path so app imports resolve.
_REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

# App import after path manipulation — noqa suppresses E402 for all below.
import app.services.retrieval.hybrid_retriever as _retriever_mod  # noqa: E402
from app.services.retrieval.hybrid_retriever import HybridRetriever  # noqa: E402

_GOLDEN_SET_PATH = Path(__file__).parent / "golden_set_queries.json"
_CONFIG_PATH = _REPO_ROOT / "configs" / "hybrid_search.yaml"
_REPORTS_DIR = Path(__file__).parent / "reports"
_REPORT_PATH = _REPORTS_DIR / "ratio_sweep_seed.md"

# Sweep step — 0.1 increments produce 11 weight combos
_STEP = 0.1


def _load_golden_set() -> list[dict]:
    with open(_GOLDEN_SET_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _chunk_is_relevant(chunk_text: str, keywords: list[str]) -> bool:
    """Return True if any keyword appears (case-insensitive) in the chunk text."""
    lower = chunk_text.lower()
    return any(kw.lower() in lower for kw in keywords)


def _mrr_at_k(hits: list[bool], k: int = 10) -> float:
    """Compute MRR@k given a boolean relevance list ordered by rank."""
    for rank, relevant in enumerate(hits[:k], start=1):
        if relevant:
            return 1.0 / rank
    return 0.0


async def _evaluate_ratio(
    golden_set: list[dict],
    bm25_weight: float,
    dense_weight: float,
) -> float:
    """Run all golden-set queries at the given weight combo and return MRR@10."""
    # Monkey-patch module-level weights for this sweep iteration.
    _retriever_mod._BM25_WEIGHT = bm25_weight  # type: ignore[attr-defined]
    _retriever_mod._DENSE_WEIGHT = dense_weight  # type: ignore[attr-defined]

    retriever = HybridRetriever()
    mrr_scores: list[float] = []

    for item in golden_set:
        ticker: str = item["ticker"]
        question: str = item["question"]
        keywords: list[str] = item["relevant_chunk_keywords"]

        try:
            result = await retriever.retrieve(query=question, ticker_filter=ticker)
        except Exception as exc:
            print(f"  [WARN] retrieve failed for {ticker!r}: {exc}")
            mrr_scores.append(0.0)
            continue

        hits = [_chunk_is_relevant(c.chunk_text, keywords) for c in result.chunks]
        mrr_scores.append(_mrr_at_k(hits, k=10))

    return sum(mrr_scores) / len(mrr_scores) if mrr_scores else 0.0


def _round2(v: float) -> float:
    return round(v, 2)


async def main() -> None:
    golden_set = _load_golden_set()
    print(f"Loaded {len(golden_set)} golden-set queries from {_GOLDEN_SET_PATH}")
    print("Starting sweep...\n")

    rows: list[tuple[float, float, float]] = []  # (bm25_w, dense_w, mrr)

    step_count = round(1.0 / _STEP) + 1
    for i in range(step_count):
        bm25_w = _round2(i * _STEP)
        dense_w = _round2(1.0 - bm25_w)
        mrr = await _evaluate_ratio(golden_set, bm25_w, dense_w)
        rows.append((bm25_w, dense_w, mrr))
        print(f"  bm25={bm25_w:.1f}  dense={dense_w:.1f}  MRR@10={mrr:.4f}")

    best = max(rows, key=lambda r: r[2])
    best_bm25, best_dense, best_mrr = best
    print(f"\nBest combo: bm25={best_bm25:.1f}  dense={best_dense:.1f}  MRR@10={best_mrr:.4f}")

    # Write winning weights back to configs/hybrid_search.yaml
    with open(_CONFIG_PATH, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)

    cfg["bm25_weight"] = best_bm25
    cfg["dense_weight"] = best_dense

    with open(_CONFIG_PATH, "w", encoding="utf-8") as fh:
        yaml.dump(cfg, fh, default_flow_style=False, sort_keys=True)

    print(f"Updated {_CONFIG_PATH} with winning weights.")

    # Build markdown report
    _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Hybrid Ratio Sweep - Seed Report",
        "",
        f"Golden set: `{_GOLDEN_SET_PATH.name}` ({len(golden_set)} queries)",
        "",
        "| BM25 weight | Dense weight | MRR@10 |",
        "|-------------|--------------|--------|",
    ]
    for bm25_w, dense_w, mrr in rows:
        marker = " **BEST**" if (bm25_w == best_bm25 and dense_w == best_dense) else ""
        lines.append(f"| {bm25_w:.1f} | {dense_w:.1f} | {mrr:.4f}{marker} |")

    lines += [
        "",
        f"**Winner:** bm25_weight={best_bm25}, dense_weight={best_dense}, MRR@10={best_mrr:.4f}",
    ]

    report_text = "\n".join(lines) + "\n"
    _REPORT_PATH.write_text(report_text, encoding="utf-8")
    print(f"Report saved to {_REPORT_PATH}")

    # Print table to stdout
    print()
    print(report_text)


if __name__ == "__main__":
    asyncio.run(main())
