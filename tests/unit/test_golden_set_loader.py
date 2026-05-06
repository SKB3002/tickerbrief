"""Unit tests for golden_set_loader — pure JSON/YAML parsing, no DB."""

import json
import os
import tempfile
from pathlib import Path

from src.eval.golden_set_loader import load_golden_set

_VALID_ENTRY = {
    "id": "test-001",
    "ticker": "NVDA",
    "market": "US",
    "question": "What is NVDA's revenue?",
    "required_citation_keywords": ["revenue", "data center"],
}


def _write_json(data: list[dict]) -> str:
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as fh:
        json.dump(data, fh)
        return fh.name


def test_loads_valid_entries():
    path = _write_json([_VALID_ENTRY])
    try:
        entries = load_golden_set(path)
        assert len(entries) == 1
        assert entries[0]["ticker"] == "NVDA"
    finally:
        os.unlink(path)


def test_skips_entry_missing_id():
    bad = {k: v for k, v in _VALID_ENTRY.items() if k != "id"}
    path = _write_json([bad, _VALID_ENTRY])
    try:
        entries = load_golden_set(path)
        assert len(entries) == 1
        assert entries[0]["id"] == "test-001"
    finally:
        os.unlink(path)


def test_skips_entry_missing_required_citation_keywords():
    bad = {k: v for k, v in _VALID_ENTRY.items() if k != "required_citation_keywords"}
    path = _write_json([bad])
    try:
        entries = load_golden_set(path)
        assert len(entries) == 0
    finally:
        os.unlink(path)


def test_returns_empty_list_for_missing_file():
    entries = load_golden_set("/nonexistent/path/golden.json")
    assert entries == []


def test_returns_empty_list_for_invalid_json():
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as fh:
        fh.write("{ this is not valid json }")
        name = fh.name
    try:
        entries = load_golden_set(name)
        assert entries == []
    finally:
        os.unlink(name)


def test_loads_multiple_valid_entries():
    second = {**_VALID_ENTRY, "id": "test-002", "ticker": "AAPL"}
    path = _write_json([_VALID_ENTRY, second])
    try:
        entries = load_golden_set(path)
        assert len(entries) == 2
        tickers = {e["ticker"] for e in entries}
        assert tickers == {"NVDA", "AAPL"}
    finally:
        os.unlink(path)


def test_actual_golden_set_file_is_valid():
    """Regression: the checked-in golden set must pass validation."""
    repo_root = Path(__file__).parent.parent.parent
    golden_path = repo_root / "src" / "eval" / "golden_set_queries.json"
    entries = load_golden_set(str(golden_path))
    assert len(entries) > 0, "Checked-in golden set must have at least one valid entry"
    for e in entries:
        assert "id" in e
        assert "ticker" in e
        assert "market" in e
        assert "question" in e
        assert "required_citation_keywords" in e
        assert isinstance(e["required_citation_keywords"], list)
        assert len(e["required_citation_keywords"]) > 0
