"""Prompt builder for follow-up query expansion.

Takes the sufficiency reviewer's follow_up_queries and expands them
into richer retrieval queries. Returns (system_prompt, user_prompt).
"""

_SYSTEM_TEMPLATE = """\
You are a search query optimizer for an equity research retrieval pipeline. \
Given a ticker, an optional analyst question, and a list of follow-up queries \
flagged as weak coverage areas, expand each follow-up query into a more \
specific, retrieval-friendly form.

Rules:
1. Output ONLY valid JSON: a list of expanded query strings. \
No markdown fences, no prose.
2. Preserve the original intent of each follow-up query — do not invent \
new dimensions.
3. Each expanded query should be a self-contained search phrase, \
not a question.
4. Aim for 5-12 words per expanded query.

Output schema: ["<expanded query>", ...]\
"""

_USER_TEMPLATE = """\
Ticker: {ticker}{question_line}
Follow-up queries to expand:
{follow_up_list}

Return the expanded queries as a JSON array of strings.\
"""


def build_query_expansion_prompt(
    canonical_ticker: str,
    original_question: str | None,
    follow_up_queries: list[str],
) -> tuple[str, str]:
    """Returns (system_prompt, user_prompt). Used to expand follow_up queries."""
    question_line = f"\nOriginal question: {original_question}" if original_question else ""

    follow_up_list = "\n".join(f"- {q}" for q in follow_up_queries)

    user_prompt = _USER_TEMPLATE.format(
        ticker=canonical_ticker,
        question_line=question_line,
        follow_up_list=follow_up_list,
    )

    return _SYSTEM_TEMPLATE, user_prompt
