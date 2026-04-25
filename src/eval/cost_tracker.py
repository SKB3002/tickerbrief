"""Estimate LLM cost from Langfuse trace data or known token counts.

CostTracker is stateless — instantiate per call or share a single instance.
Never raises: all public methods return None / 0.0 on failure.
"""

import sys
from pathlib import Path

import structlog

_REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

log = structlog.stdlib.get_logger()


class CostTracker:
    """Estimate USD cost for LLM calls using per-model token pricing.

    Groq free-tier pricing approximations (as of 2024):
      llama-3.3-70b-versatile: input $0.59/1M tokens, output $0.79/1M tokens
      llama-3.1-8b-instant:    input $0.05/1M tokens, output $0.08/1M tokens

    Google Gemini Flash pricing:
      gemini-2.0-flash:        input $0.075/1M tokens, output $0.30/1M tokens
    """

    COST_TABLE: dict[str, dict[str, float]] = {
        "llama-3.3-70b-versatile": {"input": 0.59e-6, "output": 0.79e-6},
        "llama-3.1-8b-instant": {"input": 0.05e-6, "output": 0.08e-6},
        "gemini-2.0-flash": {"input": 0.075e-6, "output": 0.30e-6},
        "default": {"input": 0.59e-6, "output": 0.79e-6},
    }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def estimate_cost_from_trace(self, run_id: str) -> float | None:
        """Fetch trace from Langfuse and sum token costs across all generations.

        Returns estimated cost in USD, or None if Langfuse is unavailable or
        the trace cannot be fetched.  Never raises.
        """
        try:
            from app.services.llm.base import _get_langfuse  # noqa: PLC0415

            lf = _get_langfuse()
            if lf is None:
                log.debug("cost_tracker_langfuse_unavailable", run_id=run_id)
                return None

            trace = lf.get_trace(run_id)
            observations = getattr(trace, "observations", None) or []

            total = 0.0
            for obs in observations:
                usage = getattr(obs, "usage", None)
                if usage is None:
                    continue
                input_tokens: int = getattr(usage, "input", 0) or 0
                output_tokens: int = getattr(usage, "output", 0) or 0
                model: str = getattr(obs, "model", None) or "default"
                total += self.estimate_cost_from_tokens(model, input_tokens, output_tokens)

            log.debug("cost_tracker_trace_computed", run_id=run_id, cost_usd=total)
            return total

        except Exception as exc:  # noqa: BLE001
            log.warning("cost_tracker_trace_failed", run_id=run_id, error=str(exc))
            return None

    def estimate_cost_from_tokens(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
    ) -> float:
        """Compute USD cost from known token counts without any API call."""
        rates = self._rates_for_model(model)
        return input_tokens * rates["input"] + output_tokens * rates["output"]

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _rates_for_model(self, model: str) -> dict[str, float]:
        """Return cost-per-token rates for a given model name.

        Matching is case-insensitive and substring-based so that versioned
        suffixes (e.g. "llama-3.3-70b-versatile-v2") still resolve.
        """
        lower = model.lower()
        for key, rates in self.COST_TABLE.items():
            if key == "default":
                continue
            if key in lower:
                return rates
        return self.COST_TABLE["default"]
