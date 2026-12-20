"""
pilot_classifier.py — Step 4 of FINAL_METHOD_FREEZE

Canonical G0-G5 classification function for Agent2-vNext experiment runners.

Precedence (per CODING_AGENT_PROMPT Step 4):
  1. G0_GENERATION_FAILURE       — candidate is None (generation failed/crashed)
  2. G1_ONTOLOGY_FAILURE         — ontology integrity errors; candidate exists but invalid IDs
  3. G4_HARD_RESIDUAL            — hard deterministic violations remain after guards
  4. G2_DETERMINISTICALLY_RESOLVED — GuardPatch applied; no hard violations
  5. G3_REVIEW_ONLY              — requires_review; no patches; no hard violations
  6. G5_SEMANTIC_AUDIT_NEEDED    — semantic uncertainty; all deterministic checks passed

IMPORTANT distinctions (per Independent Review):
  - verification runtime failure (verification=None with no guard errors) is NOT G1.
    It is INFRA_VERIFICATION_FAILURE — experiment-invalid for that case.
  - route REVIEW + no patch + no hard violation => G3
  - GuardPatch + no hard violation => G2 even if route REVIEW
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ClassificationResult:
    category: Literal[
        "G0_GENERATION_FAILURE",
        "G1_ONTOLOGY_FAILURE",
        "G4_HARD_RESIDUAL",
        "G2_DETERMINISTICALLY_RESOLVED",
        "G3_REVIEW_ONLY",
        "G5_SEMANTIC_AUDIT_NEEDED",
        "INFRA_VERIFICATION_FAILURE",
    ]
    reason: str


def classify_case(
    candidate_exists: bool,
    guard_errors: tuple,           # tuple of GuardError
    guard_patches: tuple,          # tuple of GuardPatch
    verification,                  # VerificationResult | None
    requires_review: bool | None,  # explicit override
) -> ClassificationResult:
    """
    Classify a single case into G0-G5 (or INFRA_VERIFICATION_FAILURE).

    Args:
        candidate_exists:  True if gen_result.candidate is not None
        guard_errors:      tuple of GuardError from GuardedCandidate.errors
        guard_patches:     tuple of GuardPatch from GuardedCandidate.patches
        verification:      VerificationResult or None
        requires_review:   explicit requires_review flag (if None, derive from verification)

    Returns:
        ClassificationResult with category and reason
    """
    # G0: No candidate produced
    if not candidate_exists:
        return ClassificationResult(
            category="G0_GENERATION_FAILURE",
            reason="gen_result.candidate is None — generation failed or was rejected",
        )

    # G1: Ontology integrity errors (invalid occupation/crew IDs)
    # Only when candidate exists — ontology errors mean the candidate has bad IDs
    ontology_errors = tuple(e for e in guard_errors if e.source == "ontology_integrity")
    if ontology_errors:
        return ClassificationResult(
            category="G1_ONTOLOGY_FAILURE",
            reason=f"ontology integrity errors: {[e.code for e in ontology_errors]}",
        )

    # Check if verification ran successfully
    has_verification = verification is not None

    # Determine requires_review — use explicit flag or derive from verification
    if requires_review is not None:
        do_review = requires_review
    elif has_verification:
        do_review = verification.requires_review
    else:
        # INFRA_VERIFICATION_FAILURE: candidate exists, no ontology errors,
        # but verification did not run (internal error)
        return ClassificationResult(
            category="INFRA_VERIFICATION_FAILURE",
            reason="verification is None after candidate generation — internal verification failure",
        )

    # Get hard_violations from verification
    hard_violations = verification.hard_violations if has_verification else ()
    has_hard = len(hard_violations) > 0

    # G4: Hard residuals remain after deterministic guards
    if has_hard:
        return ClassificationResult(
            category="G4_HARD_RESIDUAL",
            reason=f"{len(hard_violations)} hard violation(s) remain after guards: {list(hard_violations)[:2]}",
        )

    # G2: GuardPatch applied (deterministic correction); no hard violations
    has_patches = len(guard_patches) > 0
    if has_patches:
        return ClassificationResult(
            category="G2_DETERMINISTICALLY_RESOLVED",
            reason=f"{len(guard_patches)} GuardPatch(es) applied; no hard violations",
        )

    # G3: requires_review; no patches; no hard violations
    if do_review:
        return ClassificationResult(
            category="G3_REVIEW_ONLY",
            reason="requires_review=True; no GuardPatch; no hard violations",
        )

    # G5: Semantic audit needed (all deterministic checks passed, but model needs audit)
    # Per pilot protocol: when requires_review is False but the model selection
    # warrants human review (this is the catch-all for semantic uncertainty)
    # Note: In the current implementation, requires_review=False with no other
    # signals means clean pass (G5 is not triggered here — it needs explicit review flag)
    # G5 is for cases where the pipeline completes but semantic quality is uncertain
    # This typically means: candidate exists, no errors, no patches, verification passed,
    # but the case was flagged for semantic audit by the router/review mechanism
    return ClassificationResult(
        category="G5_SEMANTIC_AUDIT_NEEDED",
        reason="all deterministic checks passed; semantic audit required",
    )


# ── Unit tests ────────────────────────────────────────────────────────────────

def _mock_guard_error(source="ontology_integrity", code="INVALID_ID", field="primary", raw_value="BAD_ID"):
    """Create a mock GuardError for testing."""
    from vnext_source.contracts import GuardError
    return GuardError(source=source, code=code, field=field, raw_value=raw_value, reason="test")


def _mock_guard_patch(source="guard", rule_id="TEST", field="primary", old_value="X", new_value="Y"):
    """Create a mock GuardPatch for testing."""
    from vnext_source.contracts import GuardPatch
    return GuardPatch(source=source, rule_id=rule_id, field=field, old_value=old_value, new_value=new_value, reason="test patch")


def _mock_verification(requires_review=False, hard_violations=None, review_flags=None):
    """Create a mock VerificationResult for testing."""
    from vnext_source.contracts import VerificationResult
    if hard_violations is None:
        hard_violations = []
    if review_flags is None:
        review_flags = []
    return VerificationResult(
        hard_violations=tuple(hard_violations),
        review_flags=tuple(review_flags),
        overall="PASS" if not (hard_violations or review_flags or requires_review) else "WARN",
        requires_review=requires_review or bool(review_flags),
        details={},
    )


class TestClassifier:
    def test_g0_no_candidate(self):
        r = classify_case(candidate_exists=False, guard_errors=(), guard_patches=(), verification=None, requires_review=None)
        assert r.category == "G0_GENERATION_FAILURE"

    def test_g1_ontology_error(self):
        err = _mock_guard_error()
        r = classify_case(candidate_exists=True, guard_errors=(err,), guard_patches=(), verification=_mock_verification(), requires_review=None)
        assert r.category == "G1_ONTOLOGY_FAILURE"

    def test_infra_verification_failure(self):
        """verification=None with no guard errors = INFRA (not G1)."""
        r = classify_case(candidate_exists=True, guard_errors=(), guard_patches=(), verification=None, requires_review=None)
        assert r.category == "INFRA_VERIFICATION_FAILURE"

    def test_g4_hard_violation(self):
        ver = _mock_verification(hard_violations=["P2:escalation=INVALID"])
        r = classify_case(candidate_exists=True, guard_errors=(), guard_patches=(), verification=ver, requires_review=None)
        assert r.category == "G4_HARD_RESIDUAL"

    def test_g2_with_patch(self):
        patch = _mock_guard_patch()
        ver = _mock_verification()
        r = classify_case(candidate_exists=True, guard_errors=(), guard_patches=(patch,), verification=ver, requires_review=None)
        assert r.category == "G2_DETERMINISTICALLY_RESOLVED"

    def test_g2_with_patch_even_if_review(self):
        """GuardPatch + review flag = G2 (patch resolves hard concern)."""
        patch = _mock_guard_patch()
        ver = _mock_verification(requires_review=True)
        r = classify_case(candidate_exists=True, guard_errors=(), guard_patches=(patch,), verification=ver, requires_review=None)
        assert r.category == "G2_DETERMINISTICALLY_RESOLVED"

    def test_g3_review_only(self):
        ver = _mock_verification(requires_review=True)
        r = classify_case(candidate_exists=True, guard_errors=(), guard_patches=(), verification=ver, requires_review=None)
        assert r.category == "G3_REVIEW_ONLY"

    def test_g5_requires_review_false_all_pass(self):
        """No errors, no patches, verification passed = G5 (semantic audit still warranted)."""
        ver = _mock_verification(requires_review=False)
        r = classify_case(candidate_exists=True, guard_errors=(), guard_patches=(), verification=ver, requires_review=None)
        assert r.category == "G5_SEMANTIC_AUDIT_NEEDED"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
