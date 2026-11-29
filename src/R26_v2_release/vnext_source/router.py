"""
vNext Phase-1.1: Deterministic Router — handles ontology integrity errors.

Changes from Phase-1:
- ontology integrity errors → EXECUTION_RECOVERY (not ESCALATE)
- GuardError (malformed input) → ESCALATE
- Both preserve raw candidate for audit
"""
from vnext_source.contracts import (
    ExecutionStatus,
    VerificationResult,
    RouteDecision,
    GuardedCandidate,
)


def route_from_guarded(
    guarded: GuardedCandidate,
    execution_status: ExecutionStatus,
    verification: VerificationResult | None,
) -> RouteDecision:
    """
    Phase-1.1 router.

    Routing priority:
    1. GuardError (malformed input) → ESCALATE
    2. Ontology integrity error (non-fatal) → EXECUTION_RECOVERY
    3. Execution not converged → EXECUTION_RECOVERY
    4. Hard violations remain → TARGETED_REPLAN
    5. Review flags → REVIEW
    6. All clear → ACCEPT
    """
    # GuardError (malformed input) → ESCALATE (fatal)
    if guarded.errors:
        # Separate fatal guard errors from ontology integrity errors.
        # R26 F2: the set is explicit and by prefix, so an integrity code added
        # by a later stage can never be mistaken for a fatal format error.
        fatal_codes = {"MALFORMED_ESCALATION", "SCHEMA_ERROR"}
        integrity_prefixes = ("INVALID_",)
        fatal_errors = [e for e in guarded.errors if e.code in fatal_codes]
        integrity_errors = [e for e in guarded.errors
                            if e.code not in fatal_codes
                            and (e.code.startswith(integrity_prefixes)
                                 or e.source.startswith("ontology_integrity"))]

        if fatal_errors:
            error_codes = [e.code for e in fatal_errors]
            error_reasons = [e.reason for e in fatal_errors]
            return RouteDecision(
                route="ESCALATE",
                reason=f"fatal guard errors: {error_codes}. Details: {'; '.join(error_reasons)}",
                hard_violations=tuple(),
                review_flags=tuple(),
            )

        # Ontology integrity errors (non-fatal) → EXECUTION_RECOVERY
        if integrity_errors:
            error_codes = [e.code for e in integrity_errors]
            error_reasons = [e.reason for e in integrity_errors]
            return RouteDecision(
                route="EXECUTION_RECOVERY",
                reason=f"ontology integrity failure: {error_codes}. "
                       f"Invalid IDs must be fixed before execution. "
                       f"Details: {'; '.join(error_reasons)}",
                hard_violations=tuple(),
                review_flags=tuple(),
            )

    if verification is None:
        return RouteDecision(
            route="ESCALATE",
            reason="internal error: no errors but verification is None",
        )

    # Execution not converged
    if not execution_status.converged:
        return RouteDecision(
            route="EXECUTION_RECOVERY",
            reason=f"generation not converged: stop_reason={execution_status.stop_reason}",
        )

    # Hard violations remain
    if verification.has_hard_violations:
        return RouteDecision(
            route="TARGETED_REPLAN",
            reason=f"{len(verification.hard_violations)} hard violation(s) remain after deterministic guards",
            hard_violations=verification.hard_violations,
        )

    # Review flags
    if verification.requires_review:
        return RouteDecision(
            route="REVIEW",
            reason=f"review flags: {list(verification.review_flags)}",
            review_flags=verification.review_flags,
        )

    # All clear
    return RouteDecision(
        route="ACCEPT",
        reason="all deterministic checks passed, no review required",
    )
