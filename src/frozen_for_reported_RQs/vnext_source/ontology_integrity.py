"""
Phase-1.1 — Ontology Integrity Validation.

Validates that generated entity IDs are grounded in the actual KB/registry.
- Valid occupation IDs: OCC_001 … OCC_050 (from KB/occupations_kb.json)
- Valid crew IDs: CREW_EMERGENCY, CREW_INSPECTION, CREW_CONSTRUCTION, CREW_NDT (exact match)

Do NOT use prefix matching (e.g. startswith("CREW_EMERGENCY")) as validity.
Do NOT silently replace invalid IDs.

On invalid IDs:
- preserve raw candidate for audit
- emit explicit typed integrity error(s)
- route must NOT be ACCEPT or REVIEW → preferred EXECUTION_RECOVERY
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
import json
from pathlib import Path

# ── Known valid IDs ─────────────────────────────────────────────────────────────
VALID_CREW_IDS: frozenset[str] = frozenset([
    "CREW_EMERGENCY",
    "CREW_INSPECTION",
    "CREW_CONSTRUCTION",
    "CREW_NDT",
])

# All 50 occupation IDs
VALID_OCCUPATION_IDS: frozenset[str] = frozenset([
    f"OCC_{str(i).zfill(3)}" for i in range(1, 51)
])


# ── Integrity Error ─────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class IntegrityError:
    """Explicit typed integrity violation for entity IDs."""
    code: str              # e.g. "INVALID_CREW_ID", "INVALID_OCCUPATION_ID"
    field: str             # which field has invalid value
    invalid_value: str     # the actual invalid string
    valid_options: tuple[str, ...]  # what was expected
    reason: str


@dataclass(frozen=True)
class IntegrityResult:
    """Result of ontology integrity validation."""
    valid: bool
    errors: tuple[IntegrityError, ...] = field(default_factory=tuple)

    @property
    def has_errors(self) -> bool:
        return len(self.errors) > 0


# ── Validator ───────────────────────────────────────────────────────────────────
class OntologyIntegrityValidator:
    """
    Validates that candidate entity IDs are grounded in the actual KB/registry.

    Rules:
    - primary/support/engineer must be valid occupation IDs (or empty for engineer)
    - crew must be an EXACT match to a valid crew registry ID
    - Do NOT use prefix matching
    - Do NOT replace invalid IDs
    """

    def validate(self, candidate: "CandidateDispatch") -> IntegrityResult:
        """
        Validate all entity IDs in a CandidateDispatch.
        Returns IntegrityResult with errors if any IDs are invalid.
        """
        errors: list[IntegrityError] = []

        # ── Primary ───────────────────────────────────────────────────────────
        if candidate.primary:
            if candidate.primary not in VALID_OCCUPATION_IDS:
                errors.append(IntegrityError(
                    code="INVALID_OCCUPATION_ID",
                    field="primary",
                    invalid_value=candidate.primary,
                    valid_options=tuple(sorted(VALID_OCCUPATION_IDS)),
                    reason=f"primary must be a valid occupation ID; got '{candidate.primary}'",
                ))

        # ── Support ──────────────────────────────────────────────────────────
        for occ in candidate.support:
            if occ not in VALID_OCCUPATION_IDS:
                errors.append(IntegrityError(
                    code="INVALID_OCCUPATION_ID",
                    field="support",
                    invalid_value=occ,
                    valid_options=tuple(sorted(VALID_OCCUPATION_IDS)),
                    reason=f"support entries must be valid occupation IDs; got '{occ}'",
                ))

        # ── Engineer ────────────────────────────────────────────────────────
        if candidate.engineer:  # empty is allowed
            if candidate.engineer not in VALID_OCCUPATION_IDS:
                errors.append(IntegrityError(
                    code="INVALID_OCCUPATION_ID",
                    field="engineer",
                    invalid_value=candidate.engineer,
                    valid_options=tuple(sorted(VALID_OCCUPATION_IDS)),
                    reason=f"engineer must be a valid occupation ID or empty; got '{candidate.engineer}'",
                ))

        # ── Crew ─────────────────────────────────────────────────────────────
        if candidate.crew:
            if candidate.crew not in VALID_CREW_IDS:
                errors.append(IntegrityError(
                    code="INVALID_CREW_ID",
                    field="crew",
                    invalid_value=candidate.crew,
                    valid_options=("CREW_EMERGENCY", "CREW_INSPECTION", "CREW_CONSTRUCTION", "CREW_NDT"),
                    reason=f"crew must be an exact valid crew-registry ID; got '{candidate.crew}'",
                ))

        return IntegrityResult(valid=(len(errors) == 0), errors=tuple(errors))


# ── Test fixtures ────────────────────────────────────────────────────────────────
# The four known-bad IDs from Phase-1 live traces:
BAD_FIXTURES = [
    ("CREW_EMERGENCY_01", "crew", "INVALID_CREW_ID"),
    ("CRW_EMERGENCY_TPD", "crew", "INVALID_CREW_ID"),
    ("ENG_HYDROSTATIC_LEAD_01", "engineer", "INVALID_OCCUPATION_ID"),
    ("ENG_PIPE_046", "engineer", "INVALID_OCCUPATION_ID"),
]
