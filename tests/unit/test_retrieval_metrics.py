"""Unit tests for retrieval_metrics — pure functions, no I/O."""

import math

import pytest

from src.eval.retrieval_metrics import (
    compute_retrieval_metrics,
    mrr_at_k,
    ndcg_at_k,
    recall_at_k,
)

_CHUNKS = [
    "Revenue grew 15% driven by data center demand.",
    "Operating expenses rose due to R&D investment.",
    "Free cash flow reached $4.2 billion this quarter.",
    "Azure cloud revenue surged 35% year-over-year.",
    "Guidance raised for full-year gaming segment.",
]


# ------------------------------------------------------------------
# mrr_at_k
# ------------------------------------------------------------------


def test_mrr_first_result_relevant():
    assert mrr_at_k(_CHUNKS, ["revenue"], k=5) == pytest.approx(1.0)


def test_mrr_second_result_relevant():
    chunks = ["no match here", "revenue grew"]
    assert mrr_at_k(chunks, ["revenue"], k=5) == pytest.approx(0.5)


def test_mrr_no_match_returns_zero():
    assert mrr_at_k(_CHUNKS, ["nonexistent_keyword_xyz"], k=5) == 0.0


def test_mrr_empty_texts_returns_zero():
    assert mrr_at_k([], ["revenue"]) == 0.0


def test_mrr_empty_keywords_returns_zero():
    assert mrr_at_k(_CHUNKS, []) == 0.0


def test_mrr_case_insensitive():
    chunks = ["AZURE CLOUD revenue"]
    assert mrr_at_k(chunks, ["azure"], k=5) == pytest.approx(1.0)


def test_mrr_k_clips_to_list_length():
    chunks = ["revenue"]
    assert mrr_at_k(chunks, ["revenue"], k=100) == pytest.approx(1.0)


# ------------------------------------------------------------------
# recall_at_k
# ------------------------------------------------------------------


def test_recall_all_keywords_found():
    keywords = ["data center", "cloud"]
    assert recall_at_k(_CHUNKS, keywords, k=5) == pytest.approx(1.0)


def test_recall_partial_keywords_found():
    keywords = ["data center", "nonexistent_xyz"]
    result = recall_at_k(_CHUNKS, keywords, k=5)
    assert result == pytest.approx(0.5)


def test_recall_no_match():
    assert recall_at_k(_CHUNKS, ["completely_absent_word"], k=5) == pytest.approx(0.0)


def test_recall_empty_texts_returns_zero():
    assert recall_at_k([], ["revenue"]) == 0.0


def test_recall_empty_keywords_vacuously_true():
    assert recall_at_k(_CHUNKS, []) == pytest.approx(1.0)


def test_recall_k_limits_search_window():
    # keyword only appears in chunk 5 (index 4); k=3 should miss it
    chunks = ["a", "b", "c", "d", "gaming revenue"]
    assert recall_at_k(chunks, ["gaming"], k=3) == pytest.approx(0.0)
    assert recall_at_k(chunks, ["gaming"], k=5) == pytest.approx(1.0)


# ------------------------------------------------------------------
# ndcg_at_k
# ------------------------------------------------------------------


def test_ndcg_perfect_ranking():
    chunks = ["revenue data", "other stuff", "more other stuff"]
    # Only first chunk is relevant → DCG = 1/log2(2) = 1.0; IDCG = same
    assert ndcg_at_k(chunks, ["revenue"], k=3) == pytest.approx(1.0)


def test_ndcg_no_relevant_docs():
    assert ndcg_at_k(_CHUNKS, ["completely_absent_word"], k=5) == pytest.approx(0.0)


def test_ndcg_empty_texts():
    assert ndcg_at_k([], ["revenue"]) == 0.0


def test_ndcg_empty_keywords():
    assert ndcg_at_k(_CHUNKS, []) == 0.0


def test_ndcg_less_than_one_when_relevant_not_first():
    chunks = ["irrelevant", "revenue info"]
    score = ndcg_at_k(chunks, ["revenue"], k=2)
    # DCG = 0 + 1/log2(3); IDCG = 1/log2(2)
    expected_dcg = 1.0 / math.log2(3)
    expected_idcg = 1.0 / math.log2(2)
    assert score == pytest.approx(expected_dcg / expected_idcg)
    assert score < 1.0


# ------------------------------------------------------------------
# compute_retrieval_metrics (combined)
# ------------------------------------------------------------------


def test_compute_returns_all_three_keys():
    result = compute_retrieval_metrics(_CHUNKS, ["revenue"])
    assert set(result.keys()) == {"mrr_at_k", "recall_at_k", "ndcg_at_k"}


def test_compute_empty_texts_all_zeros():
    result = compute_retrieval_metrics([], ["revenue"])
    assert result == {"mrr_at_k": 0.0, "recall_at_k": 0.0, "ndcg_at_k": 0.0}


def test_compute_scores_in_valid_range():
    result = compute_retrieval_metrics(_CHUNKS, ["azure", "revenue", "gaming"], k=5)
    for key, val in result.items():
        assert 0.0 <= val <= 1.0, f"{key}={val} out of [0, 1]"
