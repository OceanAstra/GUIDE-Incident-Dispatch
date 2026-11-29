"""
Phase-1.3 — Persistent Experiment Budget Ledger (FREEZE1 closure).

FREEZE1_CONTRACT §4 requires:
- experiment_id: identifies the experiment phase
- selected_case_uids: list of case UIDs selected for this experiment
- max_provider_calls: max LLM calls allowed
- provider_calls_used: number of calls made (≡ spent)
- created_at: ledger creation timestamp
- sealed: whether selected_case_uids is locked

Case selection is sealed before first call.
Process restart must not reset the counter.
Freeze-1 itself runs zero provider calls.
"""
from __future__ import annotations
import json
import threading
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

# Default path — override via init() in tests
DEFAULT_LEDGER_PATH = Path("/root/autodl-tmp/nie-agent-work/output/01_实验与阶段结果/AGENT2_VNEXT_FREEZE1_FINAL_CLOSURE_RESULT/BUDGET_LEDGER.json")

_ledger_lock = threading.Lock()
# In-memory cache — synced to disk on every operation
_budget_cache: dict | None = None
# Path can be overridden per-test
_ledger_path: Path = DEFAULT_LEDGER_PATH


def create_new_ledger(ledger_path: Path | str | None = None,
                       experiment_id: str = "FREEZE1",
                       max_provider_calls: int = 2,
                       selected_case_uids: list[str] | None = None) -> None:
    """
    Create a FRESH ledger at ledger_path.
    Always overwrites any existing ledger.
    Use open_existing_ledger() to reopen without resetting.
    """
    global _budget_cache, _ledger_path
    if ledger_path is not None:
        _ledger_path = Path(ledger_path)
    if selected_case_uids is None:
        selected_case_uids = []
    ledger = {
        "experiment_id": experiment_id,
        "selected_case_uids": list(selected_case_uids),
        "max_provider_calls": max_provider_calls,
        "provider_calls_used": 0,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sealed": False,
        "total_budget": max_provider_calls,
        "spent": 0,
        "remaining": max_provider_calls,
        "transactions": [],
    }
    _save_ledger(ledger)
    _budget_cache = ledger


def open_existing_ledger(ledger_path: Path | str | None = None,
                         expected_experiment_id: str | None = None) -> None:
    """
    Open an EXISTING ledger without resetting counters.
    Process restart + re-open must preserve spent/remaining.

    Raises FileNotFoundError if no ledger exists at path.
    Raises ValueError if experiment_id mismatch.
    """
    global _budget_cache, _ledger_path
    if ledger_path is not None:
        _ledger_path = Path(ledger_path)
    if not _ledger_path.exists():
        raise FileNotFoundError(
            f"No existing ledger found at {_ledger_path}. "
            "Call create_new_ledger() first."
        )
    ledger = _load_ledger()
    if expected_experiment_id is not None:
        if ledger.get("experiment_id") != expected_experiment_id:
            raise ValueError(
                f"Experiment ID mismatch: expected {expected_experiment_id}, "
                f"got {ledger.get('experiment_id')}"
            )
    _budget_cache = ledger


# Backward compat alias
def init(ledger_path: Path | str | None = None, experiment_id: str = "FREEZE1",
         max_provider_calls: int = 2) -> None:
    """Alias for create_new_ledger (creates fresh ledger, overwrites existing)."""
    create_new_ledger(ledger_path, experiment_id, max_provider_calls)


def _load_ledger() -> dict:
    """Load ledger from disk (no cache). Caller holds lock."""
    global _ledger_path
    with open(_ledger_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_ledger(ledger: dict) -> None:
    global _ledger_path
    _ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with open(_ledger_path, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)


def _ensure_cache() -> dict:
    global _budget_cache
    if _budget_cache is None:
        _budget_cache = _load_ledger()
    return _budget_cache


def check_available(amount: int = 1) -> bool:
    """True if at least `amount` budget remaining."""
    with _ledger_lock:
        ledger = _ensure_cache()
        return ledger["remaining"] >= amount


def charge(amount: int = 1, reason: str = "", phase: str = "") -> bool:
    """
    Deduct `amount` from budget. Returns True if within budget, False if exhausted.
    Writes transaction to disk ledger.
    """
    with _ledger_lock:
        ledger = _ensure_cache()
        if ledger["remaining"] < amount:
            return False
        ledger["remaining"] -= amount
        ledger["spent"] += amount
        ledger["provider_calls_used"] += amount
        ledger["transactions"].append({
            "ts": datetime.now(timezone.utc).isoformat(),
            "delta": -amount,
            "reason": reason,
            "phase": phase,
        })
        _save_ledger(ledger)
        return True


def get_budget() -> dict:
    """Return current budget snapshot (does not mutate)."""
    with _ledger_lock:
        return _ensure_cache().copy()


def reset_budget(new_total: int = 2, experiment_id: str = "FREEZE1",
                 phase: str = "") -> None:
    """Reset budget for a new experiment phase."""
    with _ledger_lock:
        ledger = _ensure_cache()
        ledger["transactions"].append({
            "ts": datetime.now(timezone.utc).isoformat(),
            "delta": "RESET",
            "reason": f"reset to {new_total}",
            "phase": phase,
        })
        ledger["experiment_id"] = experiment_id
        ledger["max_provider_calls"] = new_total
        ledger["total_budget"] = new_total
        ledger["remaining"] = new_total
        ledger["spent"] = 0
        ledger["provider_calls_used"] = 0
        # Unseal on reset so new cases can be selected
        ledger["sealed"] = False
        ledger["selected_case_uids"] = []
        _save_ledger(ledger)


def set_selected_cases(case_uids: list[str]) -> None:
    """
    Set the list of case UIDs selected for this experiment.
    Raises RuntimeError if cases are already sealed.
    """
    with _ledger_lock:
        ledger = _ensure_cache()
        if ledger.get("sealed", False):
            raise RuntimeError(
                "selected_case_uids is sealed and cannot be changed. "
                "Case selection must be finalized before first provider call."
            )
        ledger["selected_case_uids"] = list(case_uids)
        _save_ledger(ledger)


def seal_selected_cases() -> None:
    """
    Seal the selected_case_uids list.
    After sealing, set_selected_cases() raises RuntimeError.
    """
    with _ledger_lock:
        ledger = _ensure_cache()
        ledger["sealed"] = True
        _save_ledger(ledger)


def get_experiment_id() -> str:
    """Return current experiment_id."""
    with _ledger_lock:
        return _ensure_cache().get("experiment_id", "UNKNOWN")


def get_selected_cases() -> list[str]:
    """Return the list of selected case UIDs (copy)."""
    with _ledger_lock:
        return list(_ensure_cache().get("selected_case_uids", []))


def is_sealed() -> bool:
    """Return whether selected_case_uids is sealed."""
    with _ledger_lock:
        return _ensure_cache().get("sealed", False)
