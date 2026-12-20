"""
vNext Phase-1.1: Deterministic GuardPipeline — Fixed stage ordering.

Changes from Phase-1:
- Guard order: escalation normalization FIRST, then P2 deterministic guard
  (Fixes Finding 5: legacy "正常" → NORMAL → P2 deterministic correction)
- GuardedCandidate carries integrity_errors separately
- Ontology integrity stage added at position 5

Logical order (GROUNDING_INTEGRITY_CONTRACT §6):
  1. escalation normalization (at boundary)
  2. fatal input/business-format checks
  3. deterministic P2 policy
  4. structural normalization
  5. ontology-ID integrity validation
  6. fault mapping
  7. HSO
  8. final structural/integrity check
  9. deterministic verification
"""
from dataclasses import replace
from vnext_source.contracts import (
    CandidateDispatch,
    GuardPatch,
    GuardedCandidate,
    GuardError,
    IntegrityResult,
)


# ── Stage 1: Escalation normalization (at boundary) ────────────────────────────
def _apply_escalation_normalization(
    candidate: CandidateDispatch, fault: dict
) -> tuple[CandidateDispatch, list[GuardPatch], list[GuardError]]:
    from vnext_source.contracts import try_normalize_escalation

    patches = []
    errors = []
    raw_escalation = candidate.escalation
    canonical = try_normalize_escalation(raw_escalation)

    if canonical is None:
        errors.append(GuardError(
            source="escalation_adapter",
            code="MALFORMED_ESCALATION",
            field="escalation",
            raw_value=raw_escalation,
            reason=f"Unrecognized escalation value '{raw_escalation}' cannot be normalized",
        ))
        return candidate, patches, errors

    if canonical != raw_escalation:
        new_c = replace(candidate, escalation=canonical)
        patches.append(GuardPatch(
            source="escalation_adapter",
            rule_id="escalation.normalize",
            field="escalation",
            old_value=raw_escalation,
            new_value=canonical,
            reason=f"Legacy escalation '{raw_escalation}' → canonical '{canonical}'",
        ))
        return new_c, patches, errors

    return candidate, patches, errors


# ── Stage 2: Fatal input/business-format checks ────────────────────────────────
# Currently covered by escalation normalization's MALFORMED_ESCALATION GuardError.
# This stage is reserved for future fatal-format checks.


# ── Stage 3: P2 Deterministic Guard (runs AFTER normalization) ─────────────────
def _apply_p2_deterministic_guard(
    candidate: CandidateDispatch, fault: dict
) -> tuple[CandidateDispatch, list[GuardPatch], list[GuardError]]:
    """
    Phase-1.1 fix: runs AFTER escalation normalization.
    Fixes Finding 5: "正常" → NORMAL → P2 requires REQUIRED for severity=4.

    For severity == 4:
      NORMAL → REQUIRED (deterministic policy)
      REQUIRED/CRITICAL preserved

    For severity >= 5:
      NORMAL/REQUIRED → CRITICAL (deterministic policy)
      CRITICAL preserved

    For severity == 5:
      OCC_029 and OCC_030 must be present in primary/support
    """
    patches = []
    errors = []
    severity = fault.get("severity", 0)
    current = candidate

    if severity == 4:
        if current.escalation == "NORMAL":
            new_c = replace(current, escalation="REQUIRED")
            patches.append(GuardPatch(
                source="P2_deterministic_guard",
                rule_id="P2.severity4.escalation",
                field="escalation",
                old_value="NORMAL",
                new_value="REQUIRED",
                reason="severity=4: deterministic escalation policy: NORMAL → REQUIRED",
            ))
            current = new_c

    elif severity >= 5:
        if current.escalation in ("NORMAL", "REQUIRED"):
            new_c = replace(current, escalation="CRITICAL")
            patches.append(GuardPatch(
                source="P2_deterministic_guard",
                rule_id="P2.severity5plus.escalation",
                field="escalation",
                old_value=current.escalation,
                new_value="CRITICAL",
                reason=f"severity={severity}: deterministic escalation policy: {current.escalation} → CRITICAL",
            ))
            current = new_c

    if severity == 5:
        required_occs = {"OCC_029", "OCC_030"}
        current_primary = current.primary
        current_support = set(current.support)
        missing = required_occs - current_support - {current_primary}
        if missing:
            new_support = list(current.support) + sorted(missing)
            new_c = replace(current, support=tuple(new_support))
            for occ in sorted(missing):
                patches.append(GuardPatch(
                    source="P2_deterministic_guard",
                    rule_id="P2.severity5.occupation",
                    field="support",
                    old_value=list(current.support),
                    new_value=new_support,
                    reason=f"severity=5: deterministic policy requires {occ} in primary/support",
                ))
            current = new_c

    return current, patches, errors


# ── Stage 4: Structural normalization ────────────────────────────────────────
def _apply_structural_normalization(
    candidate: CandidateDispatch, fault: dict
) -> tuple[CandidateDispatch, list[GuardPatch], list[GuardError]]:
    patches = []
    errors = []
    c = candidate

    seen = set()
    new_support = []
    for occ in c.support:
        if occ not in seen:
            seen.add(occ)
            new_support.append(occ)
    if len(new_support) != len(c.support):
        patches.append(GuardPatch(
            source="structural_normalization",
            rule_id="structural.dedup_support",
            field="support",
            old_value=list(c.support),
            new_value=new_support,
            reason="support had duplicates, deduplicated",
        ))
        c = replace(c, support=tuple(new_support))

    if c.primary and c.primary in c.support:
        new_support = [o for o in c.support if o != c.primary]
        patches.append(GuardPatch(
            source="structural_normalization",
            rule_id="structural.primary_not_in_support",
            field="support",
            old_value=list(c.support),
            new_value=new_support,
            reason=f"primary {c.primary} was in support, removed",
        ))
        c = replace(c, support=tuple(new_support))

    return c, patches, errors


# ── Stage 5: Ontology-ID integrity validation (Phase-1.1 new) ──────────────────
def _apply_ontology_integrity(
    candidate: CandidateDispatch, fault: dict,
    integrity_result: IntegrityResult | None
) -> tuple[CandidateDispatch, list[GuardPatch], list[GuardError]]:
    """
    Phase-1.1 new stage: validates entity IDs against the actual KB/registry.

    Does NOT replace invalid IDs.
    Does NOT route to ACCEPT/REVIEW if invalid.
    Emits explicit IntegrityErrors carried in GuardedCandidate.errors.
    """
    patches = []
    errors = []
    if integrity_result is None:
        return candidate, patches, errors

    # Convert IntegrityErrors to GuardErrors for uniform handling
    for ie in integrity_result.errors:
        errors.append(GuardError(
            source="ontology_integrity",
            code=ie.code,
            field=ie.field,
            raw_value=ie.invalid_value,
            reason=ie.reason,
        ))

    return candidate, patches, errors


# ── Stage 6: Fault mapping ────────────────────────────────────────────────────
def _apply_fault_mapping(
    candidate: CandidateDispatch, fault: dict,
    fault_mapping_result: dict | None
) -> tuple[CandidateDispatch, list[GuardPatch], list[GuardError]]:
    patches = []
    errors = []
    if not fault_mapping_result:
        return candidate, patches, errors

    rules = fault_mapping_result.get("matched_rules", [])
    confidence_base = fault_mapping_result.get("confidence_base", 0)
    if not rules or confidence_base < 0.85:
        return candidate, patches, errors

    rule = rules[0]
    rule_primary = rule.get("primary_occupation", "")
    if not rule_primary or candidate.primary == rule_primary:
        return candidate, patches, errors

    old_primary = candidate.primary
    old_support_list = list(candidate.support)

    support_occupations = rule.get("support_occupations", [])
    new_support_list = list(old_support_list)
    if old_primary and old_primary not in support_occupations:
        new_support_list.insert(0, old_primary)

    new_candidate = replace(candidate, primary=rule_primary, support=tuple(new_support_list))
    patches.append(GuardPatch(
        source="fault_mapping",
        rule_id=rule.get("rule_id", "unknown"),
        field="primary",
        old_value=old_primary,
        new_value=rule_primary,
        reason=f"fault_mapping rule enforces primary={rule_primary}",
    ))
    if old_support_list != new_support_list:
        patches.append(GuardPatch(
            source="fault_mapping",
            rule_id=rule.get("rule_id", "unknown"),
            field="support",
            old_value=old_support_list,
            new_value=new_support_list,
            reason=f"old primary {old_primary} moved to support",
        ))

    return new_candidate, patches, errors


# ── Stage 7: HSO ───────────────────────────────────────────────────────────────
import sys
from pathlib import Path
sys.path.insert(0, str(Path("/root/autodl-tmp/nie-agent-work")))
from core.hso_override import HSO_MANDATORY_STATIC


# R26 F3: canonical crew registry — exact match only (mirrors
# vnext_source/ontology_integrity.py::VALID_CREW_IDS).
VALID_CREW_IDS = frozenset([
    "CREW_EMERGENCY", "CREW_INSPECTION", "CREW_CONSTRUCTION", "CREW_NDT",
])


class StaticHSOAdapter:
    def __init__(self, static_rules: dict | None = None):
        self._rules = static_rules if static_rules is not None else dict(HSO_MANDATORY_STATIC)

    @property
    def static_rules_hash(self) -> str:
        import hashlib, json
        serializable = {f"{k[0]}|||{k[1]}": v for k, v in self._rules.items()}
        return hashlib.sha256(json.dumps(serializable, sort_keys=True).encode()).hexdigest()[:16]

    def apply(self, cand_dict: dict, fault: dict) -> dict:
        dispatch = dict(cand_dict)
        override_reasons = []
        fault_type = fault.get("type", "")
        severity = fault.get("severity", 0)
        # HOTFIX Blocker F: honest None handling — do NOT coerce to 0/False
        pressure_ratio = fault.get("pressure_ratio")
        has_ffs = fault.get("has_ffs_trigger")

        if severity >= 4:
            if not dispatch.get("escalation"):
                dispatch["escalation"] = {4: "WARN", 5: "CRITICAL"}.get(severity, "WARN")
            # R26 F3: exact registry membership. A prefix match would accept
            # "CREW_EMERGENCY_01" as a legal emergency crew; the raw value is kept.
            # R27-P5FIX: the role requirement applies at severity>=4 whatever the
            # input tier. Invalid IDs are still recorded for PRE_RAW integrity.
            raw_crew = dispatch.get("crew", "")
            if raw_crew != "CREW_EMERGENCY":
                if raw_crew not in VALID_CREW_IDS:
                    dispatch.setdefault("_invalid_crew_raw", raw_crew)
                dispatch["crew"] = "CREW_EMERGENCY"
                override_reasons.append(
                    f"HSO强制: severity≥4 → CREW_EMERGENCY（原值 {raw_crew!r}）")

        mandatory_key = (fault_type, severity)
        if mandatory_key in self._rules:
            required = list(self._rules[mandatory_key])
            current_primary = dispatch.get("primary", "")
            current_support = list(dispatch.get("support", []))
            if severity == 5 and "OCC_029" in required:
                if current_primary != "OCC_029":
                    if current_primary and current_primary not in required:
                        current_support.insert(0, current_primary)
                    dispatch["primary"] = "OCC_029"
            for occ in required:
                if occ != dispatch.get("primary") and occ not in current_support:
                    current_support.append(occ)
                    override_reasons.append(f"HSO强制派出:{occ}")
            dispatch["support"] = current_support

        if pressure_ratio is not None and pressure_ratio >= 0.85:
            dispatch["pressure_ban"] = True
            override_reasons.append(f"工艺禁带压(压力比{pressure_ratio:.2f})")
            if "OCC_001" not in dispatch.get("support", []):
                dispatch.setdefault("support", []).insert(0, "OCC_001")

        all_occs = [dispatch.get("primary", "")] + list(dispatch.get("support", []))
        if any(o in all_occs for o in ["OCC_008", "OCC_009"]):
            if "OCC_037" not in dispatch.get("support", []):
                dispatch.setdefault("support", []).append("OCC_037")

        if has_ffs is True:
            if "OCC_014" not in dispatch.get("support", []):
                dispatch.setdefault("support", []).append("OCC_014")

        dispatch["override_reasons"] = override_reasons
        return dispatch


def _apply_hso(
    candidate: CandidateDispatch, fault: dict
) -> tuple[CandidateDispatch, list[GuardPatch], list[GuardError]]:
    pre_fields = {
        "primary": candidate.primary,
        "support": tuple(candidate.support),
        "crew": candidate.crew,
        "escalation": candidate.escalation,
    }
    cand_dict = candidate.to_dict()
    static_adapter = StaticHSOAdapter()
    patched_dict = static_adapter.apply(cand_dict, fault)

    patches = []
    errors = []
    post_fields = {
        "primary": patched_dict.get("primary", ""),
        "support": tuple(patched_dict.get("support", [])),
        "crew": patched_dict.get("crew", ""),
        "escalation": patched_dict.get("escalation", "NORMAL"),
    }

    for field_name in ["primary", "support", "crew", "escalation"]:
        old_val = pre_fields[field_name]
        new_val = post_fields[field_name]
        if old_val != new_val:
            patches.append(GuardPatch(
                source="HSO",
                rule_id="HSO.override.static",
                field=field_name,
                old_value=old_val,
                new_value=new_val,
                reason=f"HSO hard constraint applied",
            ))

    new_cand = CandidateDispatch.from_dict(patched_dict)
    return new_cand, patches, errors


# ── Stage 8: Final structural/integrity check ────────────────────────────────
def _apply_final_structural_check(
    candidate: CandidateDispatch, fault: dict
) -> tuple[CandidateDispatch, list[GuardPatch], list[GuardError]]:
    patches = []
    errors = []
    c = candidate

    seen = set()
    new_support = []
    for occ in c.support:
        if occ not in seen:
            seen.add(occ)
            new_support.append(occ)
    if len(new_support) != len(c.support):
        patches.append(GuardPatch(
            source="final_structural_check",
            rule_id="final.dedup_support",
            field="support",
            old_value=list(c.support),
            new_value=new_support,
            reason="post-guard deduplication",
        ))
        c = replace(c, support=tuple(new_support))

    if c.primary and c.primary in c.support:
        new_support = [o for o in c.support if o != c.primary]
        patches.append(GuardPatch(
            source="final_structural_check",
            rule_id="final.primary_not_in_support",
            field="support",
            old_value=list(c.support),
            new_value=new_support,
            reason=f"primary {c.primary} in support, removed by final check",
        ))
        c = replace(c, support=tuple(new_support))

    return c, patches, errors


# ── Schema Validation (Phase-1.3 new) ─────────────────────────────────────────
# Canonical SINGLE_RAW field names — aliases must be REJECTED with SCHEMA_ERROR
_CANONICAL_SINGLE_RAW_FIELDS = frozenset({
    "action",
    "primary", "support", "crew", "engineer",
    "escalation", "actions", "confidence",
    "dispatch", "final_dispatch",
})
# Known aliases that must be rejected (not silently mapped)
_ALIAS_MAP = {
    "primary_position": "primary",
    "supporting": "support",
    "supporting_positions": "support",
    "supporting_crews": "support",
    "crews": "crew",
    "final_dispatch_string": "final_dispatch",
}


class SchemaValidationError(Exception):
    """Raised when SINGLE_RAW output violates canonical schema."""
    def __init__(self, violations: list[dict]):
        self.violations = violations
        super().__init__(f"SCHEMA_ERROR: {violations}")


def validate_single_raw_schema(parsed: dict) -> list[dict]:
    """
    Strictly validate a SINGLE_RAW parsed output against canonical schema.
    Validates outer structure and nested final_dispatch fields.
    Returns list of violation dicts (empty = valid).
    Raises SchemaValidationError on violations.
    """
    violations = []

    # Outer structure: only "action" and "final_dispatch" allowed
    for field in parsed:
        if field == "action":
            if not isinstance(parsed[field], str):
                violations.append({
                    "type": "TYPE_ERROR", "field": "action",
                    "expected": "string", "got": type(parsed[field]).__name__,
                    "message": "action must be string",
                })
            continue
        if field == "final_dispatch":
            if not isinstance(parsed[field], dict):
                violations.append({
                    "type": "TYPE_ERROR", "field": "final_dispatch",
                    "expected": "dict", "got": type(parsed[field]).__name__,
                    "message": "final_dispatch must be dict",
                })
            continue
        violations.append({
            "type": "UNKNOWN_FIELD", "field": field,
            "message": f"Unknown top-level field '{field}'",
        })

    # Validate final_dispatch nested fields
    fd = parsed.get("final_dispatch", {})
    CANONICAL_FD_FIELDS = frozenset({
        "primary", "support", "crew", "engineer",
        "escalation", "actions", "confidence",
    })
    for field in fd:
        if field in _ALIAS_MAP:
            violations.append({
                "type": "ALIAS",
                "field": f"final_dispatch.{field}",
                "canonical": _ALIAS_MAP[field],
                "message": f"Alias '{field}' must be replaced with canonical '{_ALIAS_MAP[field]}'",
            })
        elif field not in CANONICAL_FD_FIELDS:
            violations.append({
                "type": "UNKNOWN_FIELD",
                "field": f"final_dispatch.{field}",
                "message": f"Unknown field '{field}' in final_dispatch",
            })
        else:
            # Type checks for known fields
            if field == "primary":
                if not isinstance(fd[field], str) and fd[field] is not None:
                    violations.append({
                        "type": "TYPE_ERROR", "field": "final_dispatch.primary",
                        "expected": "string|null", "got": type(fd[field]).__name__,
                        "message": "primary must be string or null",
                    })
            elif field == "support":
                if not isinstance(fd[field], (list, tuple)):
                    violations.append({
                        "type": "TYPE_ERROR", "field": "final_dispatch.support",
                        "expected": "list", "got": type(fd[field]).__name__,
                        "message": "support must be list",
                    })
            elif field == "crew":
                if not isinstance(fd[field], str):
                    violations.append({
                        "type": "TYPE_ERROR", "field": "final_dispatch.crew",
                        "expected": "string", "got": type(fd[field]).__name__,
                        "message": "crew must be string",
                    })
            elif field == "actions":
                if not isinstance(fd[field], (list, tuple)):
                    violations.append({
                        "type": "TYPE_ERROR", "field": "final_dispatch.actions",
                        "expected": "list", "got": type(fd[field]).__name__,
                        "message": "actions must be list",
                    })

    return violations


# ── Main GuardPipeline ────────────────────────────────────────────────────────
_FATAL_GUARD_ERROR_CODES = {"MALFORMED_ESCALATION", "SCHEMA_ERROR"}


class GuardPipeline:
    """
    Phase-1.1 GuardPipeline with fixed stage ordering.

    Order (GROUNDING_INTEGRITY_CONTRACT §6):
      1. escalation normalization (at boundary) — FIRST
      2. fatal input/business-format checks
      3. deterministic P2 policy — runs AFTER normalization (Fixes Finding 5)
      4. structural normalization
      5. ontology-ID integrity validation (NEW)
      6. fault mapping
      7. HSO
      8. final structural/integrity check

    Gate-0B: fatal GuardError short-circuits later stages.
    Ontology integrity errors do NOT short-circuit (they are non-fatal routing signals).
    """
    STAGE_ORDER = [
        "escalation_normalization",
        "p2_deterministic_guard",
        "structural_normalization",
        "ontology_integrity",
        "fault_mapping",
        "hso",
        "final_structural_check",
    ]

    # R26 F2: the ontology-integrity stage is now ACTIVE by default.
    # Historically `integrity_result=None` made stage 5 a no-op, so the formal
    # runner (which never passed a validator) could not detect an invalid ID at
    # all and invalid IDs reached ACCEPT/REVIEW. Two boundaries are validated:
    #   PRE_RAW     — the candidate exactly as produced by the model, before any
    #                 stage rewrites a field. An illegal ID must never be silently
    #                 repaired away; it is recorded here.
    #   POST_GUARD  — the final candidate. A field changed by a later stage cannot
    #                 escape validation.
    # Passing `integrity_result=` still works and takes precedence for PRE_RAW,
    # so existing callers keep their behaviour; POST_GUARD always runs.
    def __init__(self, fault_mapping_result: dict | None = None,
                 integrity_result=None, validate_integrity: bool = True):
        self.fault_mapping_result = fault_mapping_result
        # Explicit injection. Read-only inside apply(): an instance reused across
        # cases must never carry one case's result into the next.
        self.integrity_result = integrity_result
        self.validate_integrity = validate_integrity
        self._integrity_boundaries = {}

    def _resolve_integrity(self, candidate: CandidateDispatch):
        """PRE_RAW integrity check. Explicit injection wins; otherwise self-validate.

        R26 F2b (state isolation): this method only READS `self.integrity_result`.
        `apply()` never writes it, so an instance that processed a case with an
        injected result cannot later treat that result as if it had been injected
        for a different candidate.
        """
        if not self.validate_integrity:
            return None, "disabled"
        if self.integrity_result is not None:
            return self.integrity_result, "injected"
        from vnext_source.ontology_integrity import OntologyIntegrityValidator
        return OntologyIntegrityValidator().validate(candidate), "self_validated_PRE_RAW"

    def apply(
        self, candidate: CandidateDispatch, fault: dict
    ) -> GuardedCandidate:
        original = candidate

        # Per-call state. Nothing below is stored on `self` except this record,
        # which is overwritten at the top of every call so a reader can never see
        # a previous case's boundaries.
        integrity_pre, integrity_mode = self._resolve_integrity(candidate)
        self._integrity_boundaries = {
            "pre_raw_mode": integrity_mode,
            "pre_raw_valid": integrity_pre.valid if integrity_pre is not None else None,
            "post_guard_valid": None,
            "short_circuited_on_fatal": None,
        }

        stages = [
            ("escalation_normalization", _apply_escalation_normalization),
            ("p2_deterministic_guard", _apply_p2_deterministic_guard),
            ("structural_normalization", _apply_structural_normalization),
            ("ontology_integrity", lambda c, f: _apply_ontology_integrity(c, f, integrity_pre)),
            ("fault_mapping", lambda c, f: _apply_fault_mapping(c, f, self.fault_mapping_result)),
            ("hso", _apply_hso),
            ("final_structural_check", _apply_final_structural_check),
        ]

        all_patches = []
        all_errors = []
        current = candidate

        for stage_name, stage_fn in stages:
            new_c, stage_patches, stage_errors = stage_fn(current, fault)
            all_patches.extend(stage_patches)
            all_errors.extend(stage_errors)

            # Gate-0B: short-circuit on FATAL GuardError only
            fatal = [e for e in stage_errors if e.code in _FATAL_GUARD_ERROR_CODES]
            if fatal:
                # Per-call state only: record that the fatal branch ran, so a
                # caller reading _integrity_boundaries cannot mistake a
                # short-circuited call for one where the POST check ran.
                self._integrity_boundaries = {
                    "pre_raw_mode": integrity_mode,
                    "pre_raw_valid": integrity_pre.valid if integrity_pre is not None else None,
                    "post_guard_valid": None,
                    "short_circuited_on_fatal": True,
                }
                return GuardedCandidate(
                    candidate=current,
                    patches=tuple(all_patches),
                    original=original,
                    errors=tuple(all_errors),
                )

            if new_c is not current:
                current = new_c

        # R26 F2: POST_GUARD integrity check on the FINAL candidate, so an ID
        # rewritten or introduced by a stage cannot slip through unevaluated.
        if self.validate_integrity:
            from vnext_source.ontology_integrity import OntologyIntegrityValidator
            post_int = OntologyIntegrityValidator().validate(current)
            self._integrity_boundaries = {
                "pre_raw_mode": integrity_mode,
                "pre_raw_valid": integrity_pre.valid if integrity_pre is not None else None,
                "post_guard_valid": post_int.valid,
                "short_circuited_on_fatal": False,
            }
            existing = {(e.code, e.field, str(e.raw_value)) for e in all_errors}
            for ie in post_int.errors:
                key = (ie.code, ie.field, str(ie.invalid_value))
                if key in existing:
                    continue
                existing.add(key)
                all_errors.append(GuardError(
                    source="ontology_integrity_post_guard",
                    code=ie.code,
                    field=ie.field,
                    raw_value=ie.invalid_value,
                    reason=ie.reason + " (detected on the final candidate)",
                ))

        return GuardedCandidate(
            candidate=current,
            patches=tuple(all_patches),
            original=original,
            errors=tuple(all_errors),
        )
