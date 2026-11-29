"""
vnext_source — Agent2-vNext Freeze-1 Core Source (Phase-1.3 baseline)
"""
from .contracts import (
    CandidateDispatch,
    CanonicalEscalation,
    CaseIdentity,
    EscalationError,
    ExecutionStatus,
    GenerationResult,
    GenerationTrace,
    GuardError,
    GuardPatch,
    GuardedCandidate,
    IntegrityError,
    IntegrityResult,
    RouteDecision,
    RuleVerdict,
    SCHEMA_VALIDATION_RULES,
    SchemaValidationError,
    SchemaValidationResult,
    SingleRawOutput,
    VerificationContext,
    VerificationResult,
    normalize_escalation_strict,
    try_normalize_escalation,
)
from .guard_pipeline import (
    validate_single_raw_schema,
)
from .candidate_generator import CandidateGeneratorAdapter


class FakeProvider:
    """Test double for LLM provider — returns a fixed raw response."""
    def __init__(self, response: str):
        self.response = response

    def generate(self, prompt: str, **kwargs) -> "FakeProviderResult":
        return FakeProviderResult(self.response)


class FakeProviderResult:
    def __init__(self, content: str):
        self.content = content

__all__ = [
    "CandidateDispatch",
    "CanonicalEscalation",
    "CaseIdentity",
    "EscalationError",
    "ExecutionStatus",
    "FakeProvider",
    "FakeProviderResult",
    "GenerationResult",
    "GenerationTrace",
    "GuardError",
    "GuardPatch",
    "GuardedCandidate",
    "IntegrityError",
    "IntegrityResult",
    "RouteDecision",
    "RuleVerdict",
    "SCHEMA_VALIDATION_RULES",
    "SchemaValidationError",
    "SchemaValidationResult",
    "SingleRawOutput",
    "VerificationContext",
    "VerificationResult",
    "normalize_escalation_strict",
    "try_normalize_escalation",
    "validate_single_raw_schema",
    "CandidateGeneratorAdapter",
]
