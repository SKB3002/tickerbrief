"""Prompt builder for equity research memo synthesis.

Returns (system_prompt, user_prompt) consumed by SynthesizerService.
The output schema is MemoLLMOutput — callers pass that as response_model
to generate_structured().
"""

import json

from app.schemas.memo_schema import MemoLLMOutput

_MEMO_LLM_OUTPUT_SCHEMA = json.dumps(MemoLLMOutput.model_json_schema(), indent=2)

_SYSTEM_TEMPLATE = """\
You are a quantitative equity research analyst. Your task is to synthesize \
provided source context into a structured research memo. You are NOT a \
financial advisor and this output is NOT financial advice — it is research \
synthesis only.

Rules you must follow:
1. Output ONLY valid JSON that exactly matches the schema shown below. \
No markdown fences, no prose outside the JSON.
2. Cite ONLY from the provided context chunks. Do not introduce external \
knowledge or hallucinate facts.
3. Reference chunks by their chunk_id integer in cited_chunk_ids.
4. If a required field cannot be answered from the provided context, \
write "insufficient data" in that field.
5. risk_factors must contain 3-7 items. catalysts must contain 2-5 items.
6. data_as_of must be an ISO date string "YYYY-MM-DD".

Required output schema:
{schema}

Disclaimer: This is research synthesis only, not financial advice.\
"""

_USER_TEMPLATE = """\
Ticker: {ticker}
Market: {market}{question_line}{event_line}

--- CONTEXT START ---
{context_text}
--- CONTEXT END ---

Return your analysis as JSON matching the required schema exactly.\
"""


def build_memo_synthesis_prompt(
    canonical_ticker: str,
    market: str,
    question: str | None,
    event_trigger: str | None,
    context_text: str,
) -> tuple[str, str]:
    """Returns (system_prompt, user_prompt) for memo synthesis."""
    system_prompt = _SYSTEM_TEMPLATE.format(schema=_MEMO_LLM_OUTPUT_SCHEMA)

    question_line = f"\nAnalyst question: {question}" if question else ""
    event_line = f"\nEvent trigger: {event_trigger}" if event_trigger else ""

    user_prompt = _USER_TEMPLATE.format(
        ticker=canonical_ticker,
        market=market,
        question_line=question_line,
        event_line=event_line,
        context_text=context_text,
    )

    return system_prompt, user_prompt
