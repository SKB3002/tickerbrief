"""RAGAS evaluation runner for the equity research agent.

Wraps ragas>=0.2 evaluate() in an async-friendly class. RAGAS is synchronous
internally so evaluate() is offloaded to a thread pool executor.

LLM routing: attempts to use a LangChain Groq wrapper backed by our settings;
falls back to RAGAS default LLM if langchain_groq is unavailable or fails.

Run: python src/eval/ragas_runner.py  (runs a quick smoke test)
"""

import asyncio
import sys
from pathlib import Path

import structlog

# Ensure repo root is on the path so app imports resolve.
_REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from app.schemas.memo_schema import MemoDetail  # noqa: E402

log = structlog.stdlib.get_logger()

_ZERO_SCORES: dict[str, float] = {
    "faithfulness": 0.0,
    "answer_relevancy": 0.0,
    "context_precision": 0.0,
    "context_recall": 0.0,
}


# ------------------------------------------------------------------
# Import guards — graceful degradation when optional deps are absent
# ------------------------------------------------------------------


def _import_ragas() -> tuple[bool, object, list]:
    """Return (available, evaluate_fn, metrics_list) or (False, None, [])."""
    try:
        from ragas import evaluate  # type: ignore[import]
        from ragas.metrics import (  # type: ignore[import]
            answer_relevancy,
            context_precision,
            context_recall,
            faithfulness,
        )

        return True, evaluate, [faithfulness, answer_relevancy, context_precision, context_recall]
    except Exception as exc:
        log.warning("ragas_import_failed", reason=str(exc))
        return False, None, []


def _import_dataset() -> tuple[bool, object]:
    """Return (available, Dataset class) or (False, None)."""
    try:
        from datasets import Dataset as _Dataset  # type: ignore[import]

        return True, _Dataset
    except Exception as exc:
        log.warning("datasets_import_failed", reason=str(exc))
        return False, None


# ------------------------------------------------------------------
# LLM builder for RAGAS
# ------------------------------------------------------------------


def _build_ragas_llm() -> object | None:
    """Try to build a LangChain Groq LLM for RAGAS. Returns None on failure."""
    try:
        from langchain_groq import ChatGroq  # type: ignore[import]  # noqa: E402

        from app.core.config import settings  # noqa: E402

        return ChatGroq(
            api_key=settings.groq_api_key,
            model_name="llama-3.3-70b-versatile",
        )
    except Exception as exc:
        log.warning(
            "ragas_custom_llm_failed", reason="falling back to ragas default LLM", error=str(exc)
        )
        return None


# ------------------------------------------------------------------
# Sync evaluation worker (runs in executor)
# ------------------------------------------------------------------


def _run_evaluate_sync(
    questions: list[str],
    answers: list[str],
    contexts: list[list[str]],
    ground_truths: list[str],
) -> list[dict[str, float]]:
    """Build a Dataset and call ragas.evaluate(). Runs synchronously."""
    ragas_available, evaluate_fn, metrics = _import_ragas()
    if not ragas_available:
        return [_ZERO_SCORES.copy() for _ in questions]

    dataset_available, dataset_cls = _import_dataset()
    if not dataset_available:
        return [_ZERO_SCORES.copy() for _ in questions]

    data = {
        "question": questions,
        "answer": answers,
        "contexts": contexts,
        "ground_truth": ground_truths,
    }
    dataset = dataset_cls.from_dict(data)

    ragas_llm = _build_ragas_llm()

    try:
        if ragas_llm is not None:
            result = evaluate_fn(dataset, metrics=metrics, llm=ragas_llm)
        else:
            result = evaluate_fn(dataset, metrics=metrics)
    except Exception as exc:
        log.warning("ragas_eval_failed", reason=str(exc))
        return [_ZERO_SCORES.copy() for _ in questions]

    # result is a ragas EvaluationResult; convert to list of per-sample dicts
    try:
        result_df = result.to_pandas()
        records = []
        for _, row in result_df.iterrows():
            records.append(
                {
                    "faithfulness": float(row.get("faithfulness", 0.0) or 0.0),
                    "answer_relevancy": float(row.get("answer_relevancy", 0.0) or 0.0),
                    "context_precision": float(row.get("context_precision", 0.0) or 0.0),
                    "context_recall": float(row.get("context_recall", 0.0) or 0.0),
                }
            )
        return records
    except Exception as exc:
        log.warning("ragas_result_parse_failed", reason=str(exc))
        return [_ZERO_SCORES.copy() for _ in questions]


# ------------------------------------------------------------------
# Public class
# ------------------------------------------------------------------


class RagasRunner:
    """Async wrapper around RAGAS>=0.2 evaluate().

    Usage::

        runner = RagasRunner()
        scores = await runner.run(
            question="What is the revenue growth?",
            answer=memo_text,
            contexts=["chunk1 ...", "chunk2 ..."],
        )
        # scores = {"faithfulness": 0.87, "answer_relevancy": 0.91, ...}
    """

    async def run(
        self,
        question: str,
        answer: str,
        contexts: list[str],
        ground_truth: str = "",
    ) -> dict[str, float]:
        """Score a single (question, answer, contexts) sample with RAGAS.

        Returns a dict with faithfulness, answer_relevancy, context_precision,
        and context_recall. Returns all zeros on any failure — never raises.
        """
        try:
            loop = asyncio.get_event_loop()
            results = await loop.run_in_executor(
                None,
                _run_evaluate_sync,
                [question],
                [answer],
                [contexts],
                [ground_truth],
            )
            return results[0] if results else _ZERO_SCORES.copy()
        except Exception as exc:
            log.warning("ragas_eval_failed", reason=str(exc))
            return _ZERO_SCORES.copy()

    async def run_batch(
        self,
        samples: list[dict],
    ) -> list[dict[str, float]]:
        """Score multiple samples in a single RAGAS evaluate() call.

        Each sample dict must contain: question, answer, contexts (list[str]).
        Optionally: ground_truth (str). Returns a list of score dicts in the
        same order as the input samples. Never raises.
        """
        if not samples:
            return []

        questions = [s["question"] for s in samples]
        answers = [s["answer"] for s in samples]
        contexts = [s["contexts"] for s in samples]
        ground_truths = [s.get("ground_truth", "") for s in samples]

        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                None,
                _run_evaluate_sync,
                questions,
                answers,
                contexts,
                ground_truths,
            )
        except Exception as exc:
            log.warning("ragas_eval_failed", phase="batch", reason=str(exc))
            return [_ZERO_SCORES.copy() for _ in samples]


# ------------------------------------------------------------------
# Helper: score a MemoDetail directly
# ------------------------------------------------------------------


def score_memo(
    memo: MemoDetail,
    contexts: list[str],
    question: str,
) -> dict[str, float]:
    """Synchronous convenience wrapper: build answer from MemoDetail and run RAGAS.

    Blocks the calling thread. Use RagasRunner.run() in async contexts instead.
    """
    answer = (
        f"Thesis: {memo.thesis}\n\n"
        f"Financials: {memo.financial_summary}\n\n"
        f"Risks: {'; '.join(memo.risk_factors)}\n\n"
        f"Catalysts: {'; '.join(memo.catalysts)}\n\n"
        f"Valuation: {memo.valuation_sanity_check}\n\n"
        f"Bear Case: {memo.bear_case}"
    )

    results = _run_evaluate_sync(
        questions=[question],
        answers=[answer],
        contexts=[contexts],
        ground_truths=[""],
    )
    return results[0] if results else _ZERO_SCORES.copy()


# ------------------------------------------------------------------
# Quick smoke test (python src/eval/ragas_runner.py)
# ------------------------------------------------------------------

if __name__ == "__main__":

    async def _smoke_test() -> None:
        runner = RagasRunner()
        scores = await runner.run(
            question="What drove revenue growth?",
            answer="Revenue grew 15% driven by cloud and AI products.",
            contexts=[
                "Cloud segment revenue increased 28% year-over-year.",
                "AI product line contributed $1.2B to total revenue.",
                "Operating margin expanded by 200bps.",
            ],
            ground_truth="Cloud and AI products drove revenue growth.",
        )
        print("Smoke test scores:")
        for metric, value in scores.items():
            print(f"  {metric}: {value:.4f}")

    asyncio.run(_smoke_test())
