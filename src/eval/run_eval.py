"""Full evaluation harness for the Equity Research Agent.

Loads the golden set, generates memos via run_memo_graph, runs retrieval
metrics and RAGAS scoring, prints a results table, writes a markdown report to
src/eval/reports/run_<timestamp>.md, and exits non-zero if any metric regresses
more than 5% below a baseline.

Run:
    python src/eval/run_eval.py
    python src/eval/run_eval.py --limit 5
    python src/eval/run_eval.py --baseline src/eval/reports/baseline.md
"""

import argparse
import asyncio
import re
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog

_REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

# All app imports after sys.path manipulation
from app.core.database import Database  # noqa: E402
from src.eval.cost_tracker import CostTracker  # noqa: E402
from src.eval.golden_set_loader import load_golden_set  # noqa: E402
from src.eval.retrieval_metrics import compute_retrieval_metrics  # noqa: E402

log = structlog.stdlib.get_logger()

_REPORTS_DIR = Path(__file__).parent / "reports"

# Thresholds loaded lazily from eval.yaml; used in the summary table.
_THRESHOLDS: dict[str, float] = {
    "mrr_at_10": 0.60,
    "recall_at_10": 0.75,
    "ragas_faithfulness": 0.90,
    "ragas_answer_relevancy": 0.80,
    "ragas_context_precision": 0.75,
}


def _load_thresholds() -> None:
    """Overwrite _THRESHOLDS from configs/eval.yaml if available."""
    try:
        import yaml  # noqa: PLC0415

        cfg_path = _REPO_ROOT / "configs" / "eval.yaml"
        with open(cfg_path, encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh)
        t = cfg.get("thresholds", {})
        _THRESHOLDS["mrr_at_10"] = t.get("mrr_at_10_target", _THRESHOLDS["mrr_at_10"])
        _THRESHOLDS["recall_at_10"] = t.get("recall_at_10_target", _THRESHOLDS["recall_at_10"])
        _THRESHOLDS["ragas_faithfulness"] = t.get(
            "ragas_faithfulness_target", _THRESHOLDS["ragas_faithfulness"]
        )
        _THRESHOLDS["ragas_answer_relevancy"] = t.get(
            "ragas_answer_relevance_target", _THRESHOLDS["ragas_answer_relevancy"]
        )
        _THRESHOLDS["ragas_context_precision"] = t.get(
            "ragas_context_precision_target", _THRESHOLDS["ragas_context_precision"]
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("thresholds_load_failed", error=str(exc))


# ------------------------------------------------------------------
# Data containers
# ------------------------------------------------------------------


@dataclass
class EntryResult:
    entry: dict
    memo: Any | None = None
    retrieval_metrics: dict[str, float] = field(default_factory=dict)
    ragas_scores: dict[str, float] = field(default_factory=dict)
    latency_s: float = 0.0
    cost_usd: float | None = None
    error: str | None = None


@dataclass
class EvalReport:
    timestamp: str
    entry_count: int
    error_count: int
    avg_mrr_at_10: float
    avg_recall_at_10: float
    avg_ndcg_at_10: float
    avg_faithfulness: float
    avg_answer_relevancy: float
    avg_context_precision: float
    avg_context_recall: float
    avg_cost_usd: float | None
    p50_latency_s: float
    entry_results: list[EntryResult]


# ------------------------------------------------------------------
# Core evaluation loop
# ------------------------------------------------------------------


async def run_evaluation(
    golden_entries: list[dict],
    limit: int | None = None,
) -> EvalReport:
    """Generate memos for each golden entry and score them."""
    from app.schemas.memo_schema import MemoRequest  # noqa: PLC0415

    # Lazy import — RagasRunner may not be present in all environments.
    ragas_runner = _build_ragas_runner()
    cost_tracker = CostTracker()

    entries = golden_entries[:limit] if limit else golden_entries
    results: list[EntryResult] = []

    for entry in entries:
        ticker: str = entry["ticker"]
        question: str = entry["question"]
        keywords: list[str] = entry["required_citation_keywords"]

        run_id = str(uuid.uuid4())
        request = MemoRequest(
            ticker_or_name=ticker,
            question=question,
            event_trigger=entry.get("event_trigger"),
        )

        start = time.monotonic()
        try:
            memo = await _generate_memo(request, run_id)
            latency_s = time.monotonic() - start
        except Exception as exc:  # noqa: BLE001
            log.error("memo_generation_failed", ticker=ticker, run_id=run_id, error=str(exc))
            results.append(EntryResult(entry=entry, error=str(exc)))
            continue

        contexts = [c.excerpt for c in memo.citations if c.excerpt]

        retrieval = compute_retrieval_metrics(contexts, keywords)
        ragas_scores = await _score_ragas(ragas_runner, memo, contexts, question)
        cost = cost_tracker.estimate_cost_from_trace(run_id)

        results.append(
            EntryResult(
                entry=entry,
                memo=memo,
                retrieval_metrics=retrieval,
                ragas_scores=ragas_scores,
                latency_s=latency_s,
                cost_usd=cost,
            )
        )
        log.info(
            "entry_evaluated",
            ticker=ticker,
            mrr=retrieval.get("mrr_at_k"),
            faithfulness=ragas_scores.get("faithfulness"),
            latency_s=round(latency_s, 2),
        )

    return _aggregate(results)


async def _generate_memo(request: Any, run_id: str) -> Any:
    """Call run_memo_graph; isolate the import so tests can mock it easily."""
    from app.services.memo.graph import run_memo_graph  # noqa: PLC0415

    return await run_memo_graph(request, run_id)


async def _score_ragas(
    runner: Any | None,
    memo: Any,
    contexts: list[str],
    question: str,
) -> dict[str, float]:
    if runner is None:
        return {}
    try:
        return await runner.score_memo(memo, contexts, question)
    except Exception as exc:  # noqa: BLE001
        log.warning("ragas_scoring_failed", error=str(exc))
        return {}


def _build_ragas_runner() -> Any | None:
    try:
        from src.eval.ragas_runner import RagasRunner  # noqa: PLC0415

        return RagasRunner()
    except Exception as exc:  # noqa: BLE001
        log.warning("ragas_runner_unavailable", error=str(exc))
        return None


# ------------------------------------------------------------------
# Aggregation
# ------------------------------------------------------------------


def _safe_avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _aggregate(results: list[EntryResult]) -> EvalReport:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    errors = [r for r in results if r.error]
    successes = [r for r in results if r.error is None]

    mrr_vals = [r.retrieval_metrics.get("mrr_at_k", 0.0) for r in successes]
    recall_vals = [r.retrieval_metrics.get("recall_at_k", 0.0) for r in successes]
    ndcg_vals = [r.retrieval_metrics.get("ndcg_at_k", 0.0) for r in successes]
    faith_vals = [r.ragas_scores.get("faithfulness", 0.0) for r in successes]
    relevancy_vals = [r.ragas_scores.get("answer_relevancy", 0.0) for r in successes]
    precision_vals = [r.ragas_scores.get("context_precision", 0.0) for r in successes]
    ctx_recall_vals = [r.ragas_scores.get("context_recall", 0.0) for r in successes]
    latencies = [r.latency_s for r in successes]
    costs = [r.cost_usd for r in successes if r.cost_usd is not None]

    p50 = statistics.median(latencies) if latencies else 0.0
    avg_cost = _safe_avg(costs) if costs else None

    return EvalReport(
        timestamp=timestamp,
        entry_count=len(results),
        error_count=len(errors),
        avg_mrr_at_10=_safe_avg(mrr_vals),
        avg_recall_at_10=_safe_avg(recall_vals),
        avg_ndcg_at_10=_safe_avg(ndcg_vals),
        avg_faithfulness=_safe_avg(faith_vals),
        avg_answer_relevancy=_safe_avg(relevancy_vals),
        avg_context_precision=_safe_avg(precision_vals),
        avg_context_recall=_safe_avg(ctx_recall_vals),
        avg_cost_usd=avg_cost,
        p50_latency_s=p50,
        entry_results=results,
    )


# ------------------------------------------------------------------
# Markdown report
# ------------------------------------------------------------------


def _status(score: float, target: float) -> str:
    return "PASS" if score >= target else "FAIL"


def _build_report(report: EvalReport) -> str:
    t = _THRESHOLDS
    lines: list[str] = [
        f"# Eval Report — {report.timestamp}",
        "",
        "## Summary",
        "",
        f"- Entries evaluated: {report.entry_count}",
        f"- Errors: {report.error_count}",
        f"- p50 latency: {report.p50_latency_s:.1f}s",
        f"- Avg cost per memo: {f'${report.avg_cost_usd:.5f}' if report.avg_cost_usd is not None else 'N/A'}",
        "",
        "| Metric | Score | Target | Status |",
        "|---|---|---|---|",
        f"| MRR@10 | {report.avg_mrr_at_10:.4f} | >= {t['mrr_at_10']:.2f} | {_status(report.avg_mrr_at_10, t['mrr_at_10'])} |",
        f"| Recall@10 | {report.avg_recall_at_10:.4f} | >= {t['recall_at_10']:.2f} | {_status(report.avg_recall_at_10, t['recall_at_10'])} |",
        f"| nDCG@10 | {report.avg_ndcg_at_10:.4f} | — | — |",
        f"| RAGAS Faithfulness | {report.avg_faithfulness:.4f} | >= {t['ragas_faithfulness']:.2f} | {_status(report.avg_faithfulness, t['ragas_faithfulness'])} |",
        f"| RAGAS Answer Relevancy | {report.avg_answer_relevancy:.4f} | >= {t['ragas_answer_relevancy']:.2f} | {_status(report.avg_answer_relevancy, t['ragas_answer_relevancy'])} |",
        f"| RAGAS Context Precision | {report.avg_context_precision:.4f} | >= {t['ragas_context_precision']:.2f} | {_status(report.avg_context_precision, t['ragas_context_precision'])} |",
        f"| RAGAS Context Recall | {report.avg_context_recall:.4f} | — | — |",
        "",
        "## Per-entry Results",
        "",
        "| # | Ticker | Market | MRR@10 | Recall@10 | Faithfulness | Latency (s) | Cost USD | Error |",
        "|---|---|---|---|---|---|---|---|---|",
    ]

    for i, r in enumerate(report.entry_results, start=1):
        ticker = r.entry.get("ticker", "?")
        market = r.entry.get("market", "?")
        mrr = f"{r.retrieval_metrics.get('mrr_at_k', 0.0):.3f}" if not r.error else "—"
        recall = f"{r.retrieval_metrics.get('recall_at_k', 0.0):.3f}" if not r.error else "—"
        faith = f"{r.ragas_scores.get('faithfulness', 0.0):.3f}" if not r.error else "—"
        lat = f"{r.latency_s:.1f}" if not r.error else "—"
        cost = f"${r.cost_usd:.5f}" if r.cost_usd is not None else "N/A"
        err = r.error or ""
        lines.append(
            f"| {i} | {ticker} | {market} | {mrr} | {recall} | {faith} | {lat} | {cost} | {err} |"
        )

    error_entries = [r for r in report.entry_results if r.error]
    if error_entries:
        lines += ["", "## Errors", ""]
        for r in error_entries:
            lines.append(f"- **{r.entry.get('ticker', '?')}**: {r.error}")

    return "\n".join(lines) + "\n"


def _write_report(report: EvalReport) -> Path:
    _REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = _REPORTS_DIR / f"run_{report.timestamp}.md"
    path.write_text(_build_report(report), encoding="utf-8")
    log.info("eval_report_written", path=str(path))
    return path


# ------------------------------------------------------------------
# Regression gate
# ------------------------------------------------------------------

_METRIC_PATTERN = re.compile(
    r"\|\s*(MRR@10|Recall@10|RAGAS Faithfulness|RAGAS Answer Relevancy|RAGAS Context Precision)"
    r"\s*\|\s*([0-9.]+)",
    re.IGNORECASE,
)

_BASELINE_KEY_MAP = {
    "mrr@10": "avg_mrr_at_10",
    "recall@10": "avg_recall_at_10",
    "ragas faithfulness": "avg_faithfulness",
    "ragas answer relevancy": "avg_answer_relevancy",
    "ragas context precision": "avg_context_precision",
}


def _parse_baseline_metrics(baseline_path: str) -> dict[str, float]:
    path = Path(baseline_path)
    if not path.exists():
        log.warning("baseline_not_found", path=baseline_path)
        return {}
    text = path.read_text(encoding="utf-8")
    parsed: dict[str, float] = {}
    for match in _METRIC_PATTERN.finditer(text):
        label = match.group(1).lower().strip()
        value = float(match.group(2))
        key = _BASELINE_KEY_MAP.get(label)
        if key:
            parsed[key] = value
    return parsed


def _check_regression(report: EvalReport, baseline_path: str | None) -> bool:
    """Return True if any tracked metric dropped more than 5% vs baseline.

    A missing baseline (first run) is not a regression.
    """
    if not baseline_path:
        return False

    baseline = _parse_baseline_metrics(baseline_path)
    if not baseline:
        return False

    metric_values = {
        "avg_mrr_at_10": report.avg_mrr_at_10,
        "avg_recall_at_10": report.avg_recall_at_10,
        "avg_faithfulness": report.avg_faithfulness,
        "avg_answer_relevancy": report.avg_answer_relevancy,
        "avg_context_precision": report.avg_context_precision,
    }

    regressed = False
    for key, current in metric_values.items():
        if key not in baseline:
            continue
        base = baseline[key]
        if base > 0 and (base - current) / base > 0.05:
            log.error(
                "metric_regression",
                metric=key,
                baseline=round(base, 4),
                current=round(current, 4),
                drop_pct=round((base - current) / base * 100, 2),
            )
            regressed = True

    return regressed


# ------------------------------------------------------------------
# DB persistence
# ------------------------------------------------------------------


async def _persist_to_db(report: EvalReport, golden_set_version: str) -> None:
    """Insert eval metrics into eval_runs. Never raises — DB failure is logged only."""
    try:
        db = Database.get_instance()
        await db.write(
            """
            INSERT INTO eval_runs
                (golden_set_version, mrr_at_10, recall_at_10,
                 ragas_faithfulness, ragas_answer_relevance,
                 ragas_context_precision, avg_cost_usd, p50_latency_s)
            VALUES
                (:golden_set_version, :mrr, :recall,
                 :faithfulness, :answer_relevance,
                 :context_precision, :cost, :latency)
            """,
            {
                "golden_set_version": golden_set_version,
                "mrr": round(report.avg_mrr_at_10, 4),
                "recall": round(report.avg_recall_at_10, 4),
                "faithfulness": round(report.avg_faithfulness, 4),
                "answer_relevance": round(report.avg_answer_relevancy, 4),
                "context_precision": round(report.avg_context_precision, 4),
                "cost": round(report.avg_cost_usd, 6) if report.avg_cost_usd is not None else None,
                "latency": round(report.p50_latency_s, 3),
            },
        )
        log.info("eval_run_persisted")
    except Exception as exc:  # noqa: BLE001
        log.warning("eval_run_persist_failed", error=str(exc))


# ------------------------------------------------------------------
# CLI entry point
# ------------------------------------------------------------------


def _print_summary(report: EvalReport) -> None:
    print(f"\n=== Eval Summary ({report.timestamp}) ===")
    print(f"Entries: {report.entry_count}  Errors: {report.error_count}")
    print(
        f"MRR@10:            {report.avg_mrr_at_10:.4f}  (target >= {_THRESHOLDS['mrr_at_10']:.2f})"
    )
    print(
        f"Recall@10:         {report.avg_recall_at_10:.4f}  (target >= {_THRESHOLDS['recall_at_10']:.2f})"
    )
    print(f"nDCG@10:           {report.avg_ndcg_at_10:.4f}")
    print(
        f"Faithfulness:      {report.avg_faithfulness:.4f}  (target >= {_THRESHOLDS['ragas_faithfulness']:.2f})"
    )
    print(
        f"Answer Relevancy:  {report.avg_answer_relevancy:.4f}  (target >= {_THRESHOLDS['ragas_answer_relevancy']:.2f})"
    )
    print(
        f"Context Precision: {report.avg_context_precision:.4f}  (target >= {_THRESHOLDS['ragas_context_precision']:.2f})"
    )
    print(f"p50 Latency:       {report.p50_latency_s:.1f}s")
    if report.avg_cost_usd is not None:
        print(f"Avg Cost/Memo:     ${report.avg_cost_usd:.5f}")


async def _main(args: argparse.Namespace) -> int:
    _load_thresholds()

    golden_entries = load_golden_set(args.golden_set)
    if not golden_entries:
        log.error("no_golden_entries_found")
        return 1

    log.info("eval_starting", total_entries=len(golden_entries), limit=args.limit)

    report = await run_evaluation(golden_entries, limit=args.limit)

    report_path = _write_report(report)
    _print_summary(report)
    print(f"\nReport: {report_path}")

    # Best-effort DB persist
    await _persist_to_db(report, golden_set_version="v1")

    regressed = _check_regression(report, args.baseline)
    if regressed:
        print("\nREGRESSION DETECTED — one or more metrics dropped > 5% vs baseline.")
        return 1

    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Phase 3 evaluation harness.")
    parser.add_argument(
        "--golden-set",
        dest="golden_set",
        default=None,
        help="Path to golden set JSON (default: from configs/eval.yaml)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="Only evaluate the first N entries (quick smoke run)",
    )
    parser.add_argument(
        "--baseline",
        default=None,
        metavar="PATH",
        help="Path to baseline markdown report for regression comparison",
    )
    parsed = parser.parse_args()
    sys.exit(asyncio.run(_main(parsed)))
