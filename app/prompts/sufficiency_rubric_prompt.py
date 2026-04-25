"""Prompt builder for the retrieval sufficiency rubric.

The LLM scores five coverage dimensions and proposes follow-up queries
to fill gaps. Returns (system_prompt, user_prompt).
"""

_SUFFICIENCY_SCHEMA = """\
{
  "financials": <float 0.0-1.0>,
  "recent_news": <float 0.0-1.0>,
  "management_commentary": <float 0.0-1.0>,
  "risk_factors": <float 0.0-1.0>,
  "peer_context": <float 0.0-1.0>,
  "follow_up_queries": ["<query>", ...]
}\
"""

_SYSTEM_TEMPLATE = """\
You are a research quality reviewer for an equity research agent. \
Your task is to evaluate how well the provided context covers the \
five dimensions needed to write a complete research memo.

Score each dimension on a scale of 0.0 (no coverage) to 1.0 (fully covered).
Propose 1-3 follow_up_queries to improve the weakest dimensions. \
follow_up_queries may be empty if all dimensions score >= 0.8.

Output ONLY valid JSON matching this schema exactly (no markdown fences):
{schema}\
"""

_USER_TEMPLATE = """\
Ticker: {ticker}{question_line}

--- CONTEXT START ---
{context_text}
--- CONTEXT END ---

Score coverage and return JSON.\
"""


def build_sufficiency_prompt(
    canonical_ticker: str,
    question: str | None,
    context_text: str,
) -> tuple[str, str]:
    """Returns (system_prompt, user_prompt) for the sufficiency rubric."""
    system_prompt = _SYSTEM_TEMPLATE.format(schema=_SUFFICIENCY_SCHEMA)

    question_line = f"\nAnalyst question: {question}" if question else ""

    user_prompt = _USER_TEMPLATE.format(
        ticker=canonical_ticker,
        question_line=question_line,
        context_text=context_text,
    )

    return system_prompt, user_prompt
