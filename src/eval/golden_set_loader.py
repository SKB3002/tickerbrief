"""Load and validate the golden evaluation set from JSON.

Default path is resolved from configs/eval.yaml → golden_set_path.
Entries missing required keys are skipped with a warning.

Run standalone to verify the golden set:
    python src/eval/golden_set_loader.py
"""

import json
import sys
from pathlib import Path

import structlog
import yaml

_REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

log = structlog.stdlib.get_logger()

_EVAL_CONFIG_PATH = _REPO_ROOT / "configs" / "eval.yaml"
_REQUIRED_KEYS = {"id", "ticker", "market", "question", "required_citation_keywords"}


def _default_golden_set_path() -> Path:
    try:
        with open(_EVAL_CONFIG_PATH, encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh)
        rel = cfg.get("golden_set_path", "data/raw/golden_set/v1.json")
        return _REPO_ROOT / rel
    except Exception as exc:
        log.warning("eval_config_unreadable", path=str(_EVAL_CONFIG_PATH), error=str(exc))
        return _REPO_ROOT / "data" / "raw" / "golden_set" / "v1.json"


def load_golden_set(path: str | None = None) -> list[dict]:
    """Load and validate golden set JSON.

    Validates each entry has: id, ticker, market, question,
    required_citation_keywords.  Skips malformed entries with a warning.
    Returns valid entries only.
    """
    resolved = Path(path) if path else _default_golden_set_path()

    if not resolved.exists():
        log.error("golden_set_not_found", path=str(resolved))
        return []

    try:
        with open(resolved, encoding="utf-8") as fh:
            raw: list[dict] = json.load(fh)
    except Exception as exc:
        log.error("golden_set_load_failed", path=str(resolved), error=str(exc))
        return []

    valid: list[dict] = []
    for i, entry in enumerate(raw):
        missing = _REQUIRED_KEYS - set(entry.keys())
        if missing:
            log.warning(
                "golden_set_entry_skipped",
                index=i,
                missing_keys=sorted(missing),
                entry_id=entry.get("id", "<no id>"),
            )
            continue
        valid.append(entry)

    log.info(
        "golden_set_loaded",
        path=str(resolved),
        total=len(raw),
        valid=len(valid),
        skipped=len(raw) - len(valid),
    )
    return valid


if __name__ == "__main__":
    entries = load_golden_set()
    print(f"Loaded {len(entries)} valid golden-set entries.")
    for e in entries[:3]:
        print(f"  {e['id']}: {e['ticker']} ({e['market']}) — {e['question'][:60]}")
