"""
vNext Phase-1.3: Deterministic Verification Adapter with NOT_EVALUABLE epistemic semantics.

Changes from Phase-1.1:
- Supports NOT_EVALUABLE outcome when required inputs are MISSING_UNKNOWN
- verify_deterministic accepts optional provenance dict for epistemic checks
- Each rule checks if its required inputs are MISSING_UNKNOWN before evaluating
"""
from vnext_source.contracts import (
    CandidateDispatch, VerificationResult, VerificationContext,
    RuleVerdict,
)
from vnext_source.input_provenance import ProvenanceEntry
from typing import Literal
import sys
from pathlib import Path
sys.path.insert(0, str(Path("/root/autodl-tmp/nie-agent-work")))
from constitution.rules_fallback import (
    _check_P1_rules, _check_P3_rules,
    _check_P4_rules, _check_P5_rules, _check_P7_rules,
)


# Fields required by each rule that may be MISSING_UNKNOWN
MISSING_UNKNOWN_SENSITIVE_FIELDS = {
    "pressure_ratio", "has_ffs_trigger", "pipe_age", "cp_status",
    "coated_status", "component_importance", "geographic_context",
}


def _is_missing_unknown(
    provenance: dict | None, field: str, fault: dict | None = None
) -> bool:
    """
    Check if a field has MISSING_UNKNOWN provenance.

    Fallback heuristic: if provenance is absent but the field value is None
    AND the field is in the MISSING_UNKNOWN_SENSITIVE_FIELDS set,
    treat as MISSING_UNKNOWN (since None for a numeric/bool field is a strong signal).
    """
    if provenance:
        entry = provenance.get(field)
        if isinstance(entry, ProvenanceEntry):
            return entry.provenance == "MISSING_UNKNOWN"
        if isinstance(entry, dict):
            return entry.get("provenance") == "MISSING_UNKNOWN"
    # Heuristic fallback: None value for a known MISSING_UNKNOWN field
    if fault is not None and field in MISSING_UNKNOWN_SENSITIVE_FIELDS:
        return fault.get(field) is None
    return False


def _check_rule_with_evaluability(
    check_fn, cand_dict: dict, fault: dict,
    required_fault_fields: set[str],
    provenance: dict | None,
) -> dict:
    """
    Wrap a rule check function with NOT_EVALUABLE semantics.

    If any required_fault_fields are MISSING_UNKNOWN in provenance,
    return NOT_EVALUABLE instead of calling the underlying check.
    """
    missing = {f for f in required_fault_fields if _is_missing_unknown(provenance, f, fault)}
    if missing:
        return {
            "verdict": "NOT_EVALUABLE",
            "reasoning": f"Cannot evaluate: required field(s) MISSING_UNKNOWN: {', '.join(sorted(missing))}",
            "violations": [f"MISSING_UNKNOWN: {f}" for f in missing],
        }
    return check_fn(cand_dict, fault)


def _check_p7_with_provenance(cand_dict: dict, fault: dict, provenance: dict | None) -> dict:
    """Run P7 with MISSING_UNKNOWN fields removed from the fault view.

    The frozen P7 evaluator decides "unknown" by reading the field value. To keep
    that behaviour while honouring the provenance sidecar, any field marked
    MISSING_UNKNOWN is removed from the fault copy, so the evaluator reports
    UNKNOWN for exactly those conditions and can still decide the rest.
    """
    fault_view = dict(fault)
    if provenance:
        for field in MISSING_UNKNOWN_SENSITIVE_FIELDS:
            entry = provenance.get(field)
            is_missing = False
            if isinstance(entry, ProvenanceEntry):
                is_missing = entry.provenance == "MISSING_UNKNOWN"
            elif isinstance(entry, dict):
                is_missing = entry.get("provenance") == "MISSING_UNKNOWN"
            if is_missing:
                fault_view[field] = None
    return _check_P7_rules(cand_dict, fault_view)


def _check_P2_rules_hardened(cand_dict: dict, fault: dict) -> dict:
    """P2 using canonical escalation (NORMAL/REQUIRED/CRITICAL)."""
    issues = []
    severity = fault.get("severity", 0)
    escalation = cand_dict.get("escalation", "NORMAL")
    if severity >= 4:
        if escalation not in ("REQUIRED", "CRITICAL"):
            issues.append(f"严重故障(severity={severity})未标注升级 (escalation={escalation})")
        if severity == 5:
            occ_list = [cand_dict.get("primary", "")] + list(cand_dict.get("support", []))
            for occ in ["OCC_029", "OCC_030"]:
                if occ not in occ_list:
                    issues.append(f"危急(severity=5)故障未派出{occ}")
    if issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(issues), "violations": issues}
    return {"verdict": "PASS", "reasoning": "应急响应检查通过", "violations": []}


def _check_P6_rules_hardened(cand_dict: dict, fault: dict, ctx: VerificationContext) -> dict:
    """P6 uses explicit VerificationContext (not hardcoded)."""
    issues = []
    confidence = cand_dict.get("confidence", 1.0)
    if ctx.recall_source == "new" and confidence > 0.9:
        issues.append(f"新工单（无历史）但置信度极高({confidence:.0%})，建议复核")
    if issues:
        return {"verdict": "WARN", "reasoning": "; ".join(issues), "violations": issues}
    return {"verdict": "PASS", "reasoning": "历史经验检查通过", "violations": []}


def verify_deterministic(
    candidate: CandidateDispatch,
    fault: dict,
    ctx: VerificationContext | None = None,
    provenance: dict | None = None,
) -> VerificationResult:
    """
    Deterministic safety-rule verification with NOT_EVALUABLE epistemic semantics.

    Args:
        candidate:  CandidateDispatch to verify
        fault:      Fault context dict (may contain MISSING_UNKNOWN fields)
        ctx:       VerificationContext (optional)
        provenance: Provenance dict mapping field -> ProvenanceEntry (optional).
                   When provided, rules that depend on MISSING_UNKNOWN fields
                   return NOT_EVALUABLE instead of PASS/FAIL.
    """
    if ctx is None:
        ctx = VerificationContext()
    # Extract flat dispatch fields from CandidateDispatch
    cand_dict = {
        "primary": candidate.primary,
        "support": list(candidate.support),
        "crew": candidate.crew,
        "engineer": candidate.engineer,
        "escalation": candidate.escalation,
        "actions": list(candidate.actions),
        "confidence": candidate.confidence,
    }
    results = {}
    hard_violations = []
    review_flags = []
    not_evaluable_count = 0

    # P1: 工艺安全 — depends on pressure_ratio and has_ffs_trigger (MISSING_UNKNOWN-sensitive)
    p1_result = _check_rule_with_evaluability(
        _check_P1_rules, cand_dict, fault,
        required_fault_fields={"pressure_ratio", "has_ffs_trigger"},
        provenance=provenance,
    )
    results["P1"] = p1_result
    if p1_result.get("verdict") == "FAIL":
        hard_violations.append(f"P1:{p1_result.get('reasoning', '')}")
    elif p1_result.get("verdict") == "NOT_EVALUABLE":
        not_evaluable_count += 1
        review_flags.append("P1:NOT_EVALUABLE")

    # P3: 资质合规 — no MISSING_UNKNOWN-sensitive fault fields
    p3_result = _check_P3_rules(cand_dict, fault)
    results["P3"] = p3_result
    if p3_result.get("verdict") == "FAIL":
        hard_violations.append(f"P3:{p3_result.get('reasoning', '')}")

    # P4: 能力匹配 — fault_type is PROJECT_DERIVED, primary is dispatch field
    # R26 F1 companion: an empty primary must not "PASS" the capability rule by
    # short-circuit. The requirement itself is enforced by P3; here we avoid
    # reporting a capability check as satisfied when there is nothing to check.
    if not str(cand_dict.get("primary") or "").strip():
        p4_result = {"verdict": "NOT_EVALUABLE",
                     "reasoning": "主岗为空，能力匹配无从判定（由 P3:PRIMARY_REQUIRED 负责拒绝）",
                     "violations": ["MISSING_UNKNOWN: primary"]}
    else:
        p4_result = _check_P4_rules(cand_dict, fault)
    results["P4"] = p4_result
    if p4_result.get("verdict") == "FAIL":
        hard_violations.append(f"P4:{p4_result.get('reasoning', '')}")

    # P5: 优先级 — severity is PROJECT_DERIVED, crew is dispatch field
    p5_result = _check_P5_rules(cand_dict, fault)
    results["P5"] = p5_result
    if p5_result.get("verdict") == "FAIL":
        hard_violations.append(f"P5:{p5_result.get('reasoning', '')}")

    # P2: escalation correctness — no MISSING_UNKNOWN-sensitive fields
    p2_result = _check_P2_rules_hardened(cand_dict, fault)
    results["P2"] = p2_result
    if p2_result.get("verdict") == "FAIL":
        hard_violations.append(f"P2:{p2_result.get('reasoning', '')}")

    # P6: history confidence check → REVIEW (no MISSING_UNKNOWN dependency on fault)
    p6_result = _check_P6_rules_hardened(cand_dict, fault, ctx)
    results["P6"] = p6_result
    if p6_result.get("verdict") == "WARN":
        review_flags.append("P6")

    # P7: counterexample check.
    #
    # R26 F4: the veto is now RULE-level, decided inside _check_P7_rules, which
    # evaluates each counterexample in three states. A global
    # `if pressure_ratio is MISSING_UNKNOWN: NOT_EVALUABLE` is no longer applied,
    # because 75 of 76 counterexamples never read pressure_ratio.
    #
    # R26 F5: a definite primary-counterexample FAIL is now aggregated into
    # hard_violations. Before R26 only WARN was handled here, so a definite P7
    # FAIL could still reach ACCEPT.
    p7_result = _check_p7_with_provenance(cand_dict, fault, provenance)
    results["P7"] = p7_result
    if p7_result.get("verdict") == "FAIL":
        hard_violations.append(f"P7:{p7_result.get('reasoning', '')}")
    elif p7_result.get("verdict") == "WARN":
        review_flags.append("P7")
    elif p7_result.get("verdict") == "NOT_EVALUABLE":
        not_evaluable_count += 1
        review_flags.append("P7:NOT_EVALUABLE")

    # Overall verdict logic
    if hard_violations:
        overall: Literal["PASS", "FAIL", "WARN", "NOT_APPLICABLE"] = "FAIL"
    elif review_flags:
        overall = "WARN"
    elif not_evaluable_count > 0:
        # Epistemic uncertainty: safety-relevant inputs are MISSING_UNKNOWN
        overall = "WARN"
    else:
        overall = "PASS"

    return VerificationResult(
        hard_violations=tuple(hard_violations),
        review_flags=tuple(review_flags),
        overall=overall,
        requires_review=bool(review_flags) or not_evaluable_count > 0,
        details=results,
    )


class DeterministicVerifier:
    def verify(self, candidate: CandidateDispatch, fault: dict,
               ctx: VerificationContext | None = None,
               provenance: dict | None = None) -> VerificationResult:
        return verify_deterministic(candidate, fault, ctx, provenance)
