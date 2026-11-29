"""
Frozen S0 System for RQ2 Repair Strategy Comparison.

S0 = {
    work_order,
    initial_plan,
    initial_dispatch,
    initial_verification,
    violated_principles,
    retrieved_context,
    config_snapshot,
    model/model_version,
    source_version_hash,
    created_at,
    s0_sha256
}

All repair strategies MUST consume the exact stored S0.
No repair strategy may regenerate the initial dispatch.
"""
import json
import hashlib
import uuid
import os
from pathlib import Path
from datetime import datetime
from typing import Optional

# S0 storage root
S0_DIR = Path("/root/autodl-tmp/nie-agent-work/experiment_artifacts/s0")


def _sha256(obj) -> str:
    """Compute SHA256 of a JSON-serializable object."""
    s = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(s.encode()).hexdigest()


def _ensure_s0_dir(run_namespace: str) -> Path:
    d = S0_DIR / run_namespace / "s0"
    d.mkdir(parents=True, exist_ok=True)
    return d


def capture_s0(
    case_id: str,
    work_order: dict,
    initial_plan: dict,
    initial_dispatch: dict,
    initial_verification: dict,
    violated_principles: list,
    retrieved_context: dict,
    config_snapshot: dict,
    model: str,
    model_version: str,
    source_version_hash: str,
    run_namespace: str = "default",
    force_new_version: bool = False,
    initial_classification: dict = {},    # NEW: T1 classification result
    initial_caps: list = [],              # NEW: T2 CAP list
) -> dict:
    """
    Capture and persist an immutable frozen S0 for a case.

    Returns the S0 dict with s0_sha256 computed.

    Raises FileExistsError if same case_id already exists in namespace
    unless force_new_version=True.
    """
    # Check immutability - fail if exists
    s0_file = _ensure_s0_dir(run_namespace) / f"{case_id}.json"
    if s0_file.exists() and not force_new_version:
        raise FileExistsError(
            f"S0 already exists for case {case_id} in namespace {run_namespace}. "
            f"Cannot overwrite. Use force_new_version=True to override."
        )

    s0 = {
        "schema_version": "1.1",
        "case_id": case_id,
        "work_order": work_order,
        "initial_plan": initial_plan,
        "initial_dispatch": initial_dispatch,
        "initial_classification": initial_classification,
        "initial_caps": initial_caps,
        "initial_verification": initial_verification,
        "violated_principles": violated_principles,
        "retrieved_context": retrieved_context,
        "config_snapshot": config_snapshot,
        "model": model,
        "model_version": model_version,
        "source_version_hash": source_version_hash,
        "created_at": datetime.utcnow().isoformat() + "Z",
        "run_id": str(uuid.uuid4()),
        "run_namespace": run_namespace,
    }

    # Compute SHA256 of the core S0 fields (excluding the sha256 field itself)
    core_fields = {k: v for k, v in s0.items() if k not in ("s0_sha256", "run_id")}
    s0["s0_sha256"] = _sha256(core_fields)

    # Persist to immutable JSON file
    with open(s0_file, "w", encoding="utf-8") as f:
        json.dump(s0, f, ensure_ascii=False, indent=2)

    return s0


def load_s0(case_id: str, run_namespace: str = "default") -> Optional[dict]:
    """
    Load a frozen S0 from storage.
    Returns None if not found.
    """
    s0_file = S0_DIR / run_namespace / "s0" / f"{case_id}.json"
    if not s0_file.exists():
        return None
    with open(s0_file, "r", encoding="utf-8") as f:
        return json.load(f)


def verify_s0_integrity(s0: dict) -> bool:
    """
    Verify S0 has not been tampered with.
    Checks SHA256 matches computed hash of core fields.
    """
    stored_hash = s0.get("s0_sha256", "")
    core_fields = {k: v for k, v in s0.items() if k not in ("s0_sha256", "run_id")}
    computed_hash = _sha256(core_fields)
    return stored_hash == computed_hash


def list_s0_cases(run_namespace: str = "default") -> list:
    """List all S0 case IDs in a namespace."""
    s0_dir = S0_DIR / run_namespace / "s0"
    if not s0_dir.exists():
        return []
    return [f.stem for f in s0_dir.glob("*.json")]


def get_s0_manifest(run_namespace: str = "default") -> dict:
    """
    Get manifest of all S0s in a namespace.
    """
    cases = list_s0_cases(run_namespace)
    s0_dir = S0_DIR / run_namespace / "s0"

    manifest = {
        "schema_version": "1.0",
        "run_namespace": run_namespace,
        "created_at": datetime.utcnow().isoformat() + "Z",
        "case_count": len(cases),
        "case_ids": sorted(cases),
        "s0_dir": str(s0_dir),
    }

    # Add SHA256 of each S0
    sha256s = {}
    for case_id in cases:
        s0 = load_s0(case_id, run_namespace)
        if s0:
            sha256s[case_id] = s0.get("s0_sha256", "")
    manifest["s0_hashes"] = sha256s

    return manifest
