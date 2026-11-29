"""
Phase-1.1 Canonical Case Loader — exact lookup by source_family + native_report_number.

Never select by legacy flattened order_id (ambiguous across source families).

Test case:
  native report number 20260017 exists in two different source families.
  Must be individually retrievable and never first-match ambiguous.
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path("/root/autodl-tmp/nie-agent-work")
PHMSA_JSONL = PROJECT_ROOT / "PHMSA数据" / "phmsa_test_set_matched.jsonl"


def load_case_canonical(
    source_family: str,
    native_report_number: str,
) -> dict:
    """
    Load a PHMSA case by canonical (source_family, native_report_number).

    Raises ValueError if not found or ambiguous.
    """
    matches = []
    with open(PHMSA_JSONL, encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            phmsa = d.get("phmsa_original", {})
            if (phmsa.get("dataset") == source_family
                    and phmsa.get("report_number") == native_report_number):
                matches.append(d)

    if not matches:
        raise ValueError(
            f"No case found: source_family={source_family}, native_report_number={native_report_number}"
        )
    if len(matches) > 1:
        raise ValueError(
            f"Ambiguous case: {len(matches)} matches for "
            f"source_family={source_family}, native_report_number={native_report_number}"
        )

    return matches[0]


def load_case_by_case_uid(case_uid: str) -> dict:
    """
    Load a PHMSA case by exact case_uid.
    Format: PHMSA::<SOURCE_FAMILY>::<NATIVE_REPORT_NUMBER>[:<SUPPLEMENTAL>]
    """
    # Parse PHMSA::source_family::report_number[:supplemental]
    parts = case_uid.split("::")
    if len(parts) < 3 or parts[0] != "PHMSA":
        raise ValueError(f"Invalid case_uid format: {case_uid}")

    source_family = parts[1]
    native_report_number = parts[2]
    return load_case_canonical(source_family, native_report_number)


def load_case_by_order_id_legacy(order_id: str) -> dict:
    """
    DEPRECATED — only for legacy compatibility.
    Uses legacy flattened order_id which can collide across source families.
    For new code, use load_case_canonical() or load_case_by_case_uid().
    """
    with open(PHMSA_JSONL, encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d.get("order_id") == order_id:
                return d
    raise ValueError(f"Case with order_id={order_id} not found")
