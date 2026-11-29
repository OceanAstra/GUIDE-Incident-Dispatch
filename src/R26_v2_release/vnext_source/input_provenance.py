"""
Phase-1.3 — Work Order Adapter: corrected provenance labels.

Changes from Phase-1.2:
- type, severity, mechanism are PROJECT_DERIVED (mapped/computed, not raw observed)
- has_ffs_trigger is MISSING_UNKNOWN (no derivation exists in PHMSA preprocessing)
- case_uid is PROJECT_DERIVED (computed from source identifiers)

Provenance semantics (per EPISTEMIC_SCHEMA_CONTRACT):
- SOURCE_OBSERVED: raw PHMSA fields (narrative, report identifiers)
- PROJECT_DERIVED: computed/mapped from raw PHMSA fields
- MISSING_UNKNOWN: not in PHMSA, no derivation shown
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Literal


Provenance = Literal["SOURCE_OBSERVED", "PROJECT_DERIVED", "MISSING_UNKNOWN"]


@dataclass(frozen=True)
class ProvenanceEntry:
    value: object
    provenance: Provenance
    note: str = ""


class WorkOrderAdapter:
    """
    Wraps a raw PHMSA record and produces an honest work_order + provenance sidecar.
    """

    def build(self) -> tuple[dict, dict]:
        provenance = {}
        wo = {}

        # ── Canonical identity — PROJECT_DERIVED ────────────────────────────────
        source_family = self._raw.get("phmsa_original", {}).get("dataset", "unknown")
        report_number = self._raw.get("phmsa_original", {}).get("report_number", "unknown")
        wo["case_uid"] = f"PHMSA::{source_family}::{report_number}"
        provenance["case_uid"] = ProvenanceEntry(
            wo["case_uid"], "PROJECT_DERIVED",
            note="computed from dataset + report_number")

        wo["legacy_order_id"] = self._raw.get("order_id", "")
        provenance["legacy_order_id"] = ProvenanceEntry(
            wo["legacy_order_id"], "SOURCE_OBSERVED",
            note="raw PHMSA order_id field")

        # ── PROJECT_DERIVED fields (mapped/computed from raw PHMSA) ────────────
        # type: mapped from ACCIDENT_CAUSE via FAULT_TYPE_MAP
        wo["type"] = self._raw.get("type")
        provenance["type"] = ProvenanceEntry(
            wo["type"], "PROJECT_DERIVED",
            note="mapped from PHMSA ACCIDENT_CAUSE via FAULT_TYPE_MAP")

        # severity: computed from fatalities + release volume
        wo["severity"] = self._raw.get("severity")
        provenance["severity"] = ProvenanceEntry(
            wo["severity"], "PROJECT_DERIVED",
            note="computed from NUM_EMP_FATALITIES + release volume")

        # mechanism: extracted from ACCIDENT_CAUSE text
        wo["mechanism"] = self._raw.get("mechanism", "")
        provenance["mechanism"] = ProvenanceEntry(
            wo["mechanism"], "PROJECT_DERIVED",
            note="extracted from PHMSA ACCIDENT_CAUSE narrative")

        # ── SOURCE_OBSERVED (raw PHMSA) ─────────────────────────────────────
        wo["description"] = self._raw.get("description", "")
        provenance["description"] = ProvenanceEntry(
            wo["description"], "SOURCE_OBSERVED",
            note="raw PHMSA NARRATIVE field")

        wo["commodity"] = self._raw.get("commodity", "")
        provenance["commodity"] = ProvenanceEntry(
            wo["commodity"], "SOURCE_OBSERVED",
            note="raw PHMSA COMMODITY_RELEASED_TYPE field")

        # ── MISSING_UNKNOWN fields — NOT in PHMSA, no derivation ──────────────
        unknown_fields = {
            "pressure_ratio": "NOT in PHMSA data",
            "pipe_age": "NOT in PHMSA data",
            "cp_status": "NOT in PHMSA data",
            "coated_status": "NOT in PHMSA data",
            "component_importance": "NOT in PHMSA data",
            "geographic_context": "NOT in PHMSA data",
        }
        for field, note in unknown_fields.items():
            wo[field] = None
            provenance[field] = ProvenanceEntry(None, "MISSING_UNKNOWN",
                note=f"NOT in PHMSA; {note}")

        # ── has_ffs_trigger — MISSING_UNKNOWN (no derivation exists) ──────────
        # Phase-1.2 labeled this PROJECT_DERIVED with default False.
        # No actual FFS derivation logic exists in parse_phmsa.py.
        # Without a shown derivation, this must be MISSING_UNKNOWN.
        wo["has_ffs_trigger"] = None
        provenance["has_ffs_trigger"] = ProvenanceEntry(
            None, "MISSING_UNKNOWN",
            note="NOT in PHMSA; no derivation shown; Phase-1.2 incorrectly used PROJECT_DERIVED with synthetic False")

        return wo, provenance

    def render_for_prompt(self, work_order: dict, provenance: dict) -> dict:
        """
        Renders work_order fields for prompt injection.
        MISSING_UNKNOWN fields are shown as '未提供'.
        """
        rendered = dict(work_order)
        rendered_provenance = {}

        for field, value in work_order.items():
            prov = provenance.get(field)
            if prov and prov.provenance == "MISSING_UNKNOWN":
                rendered[field] = "未提供"
                rendered_provenance[field] = "MISSING_UNKNOWN"
            else:
                rendered_provenance[field] = prov.provenance if prov else "UNKNOWN"

        return rendered, rendered_provenance

    @property
    def _raw(self):
        # Support both dict-init and legacy attribute-init
        return self.__dict__.get("_raw", {})
