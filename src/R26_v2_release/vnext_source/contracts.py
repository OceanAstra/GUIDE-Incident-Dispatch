"""
vNext Phase-1.3: Strict Schema Validation — Epistemic Integrity.

Changes from Phase-1.1:
- SCHEMA_VALIDATION_RULES: documents canonical field names and strict types
- SchemaValidationError, SchemaValidationResult: structured SCHEMA_ERROR reporting
- SINGLE_RAW parser now rejects aliases and type mismatches (no silent coercion)
"""

# ── Strict Schema for SINGLE_RAW Parser ────────────────────────────────────────
SCHEMA_VALIDATION_RULES = {
    "description": (
        "SINGLE_RAW parser strict schema. The LLM output 'final_dispatch' dict "
        "MUST use only canonical field names and correct types. Aliases and type "
        "mismatches are SCHEMA_ERROR, never silently coerced."
    ),
    "canonical_fields": frozenset({
        "primary", "support", "crew", "engineer",
        "escalation", "actions", "confidence",
    }),
    # Known aliases that must be rejected with SCHEMA_ERROR
    "known_aliases": frozenset({
        "primary_position",    # alias for primary
        "supporting",          # alias for support
        "final_dispatch_string",  # alias for final_dispatch output format
        "position",            # ambiguous
        "crew_type",           # alias for crew
    }),
    "field_types": {
        # (required_type, description)
        "primary":     (str,      "string occupation ID, non-empty"),
        "support":     (list,     "list of string occupation IDs"),
        "crew":        (str,      "string crew ID"),
        "engineer":    (str,      "string engineer name/ID"),
        "escalation":  (str,      "string: NORMAL | REQUIRED | CRITICAL"),
        "actions":     (list,     "list of string action IDs"),
        "confidence":  (float,    "float in [0.0, 1.0]"),
    },
    "no_coercion": (
        "Type mismatches (e.g., support as string, crew as list) are SCHEMA_ERROR. "
        "No automatic conversion is performed."
    ),
}


# ── Legacy aliases for reference (not used in strict parsing) ──────────────────
_ALIAS_MAP = {
    # "primary_position": "primary",   # commented out — aliases are errors, not mappings
}
from dataclasses import dataclass, field
from typing import Literal


# ── GuardError (BLOCKER 1 fix) ─────────────────────────────────────────────────
@dataclass(frozen=True)
class GuardError:
    source: str
    code: str
    field: str
    raw_value: object
    reason: str


# ── IntegrityError (Phase-1.1 new) ───────────────────────────────────────────
@dataclass(frozen=True)
class IntegrityError:
    """Explicit entity-ID grounding violation from OntologyIntegrityValidator."""
    code: str
    field: str
    invalid_value: str
    valid_options: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class IntegrityResult:
    """Result of ontology integrity validation."""
    valid: bool
    errors: tuple[IntegrityError, ...] = field(default_factory=tuple)


# ── Canonical Escalation ────────────────────────────────────────────────────────
CanonicalEscalation = Literal["NORMAL", "REQUIRED", "CRITICAL"]


class EscalationError(ValueError):
    pass


def try_normalize_escalation(value: str | None) -> CanonicalEscalation | None:
    if value is None:
        return None
    key = str(value).strip()
    MAP = {
        "NORMAL": "NORMAL", "REQUIRED": "REQUIRED", "CRITICAL": "CRITICAL",
        "正常": "NORMAL", "需要升级": "REQUIRED", "必须升级": "CRITICAL",
        "关注": "REQUIRED", "警告": "REQUIRED", "严重": "CRITICAL", "危急": "CRITICAL",
        "normal": "NORMAL", "warning": "REQUIRED", "critical": "CRITICAL",
        "elevated": "REQUIRED", "high": "CRITICAL", "error": "CRITICAL",
        "WARN": "REQUIRED",
    }
    return MAP.get(key, None)


def normalize_escalation_strict(value: str | None) -> CanonicalEscalation:
    result = try_normalize_escalation(value)
    if result is None:
        raise EscalationError(f"Unrecognized escalation value: {value!r}")
    return result


# ── CandidateDispatch (FLAT structure — HOTFIX Step 1) ─────────────────────────
# IMPORTANT: Internal business-state is FLAT. External LLM JSON is NESTED.
# This flat structure is required so dataclasses.replace() works throughout
# GuardPipeline stages.
@dataclass(frozen=True)
class CandidateDispatch:
    primary: str
    support: tuple[str, ...]
    crew: str
    engineer: str
    escalation: str
    actions: tuple[str, ...]
    confidence: float

    @classmethod
    def from_dict(cls, d: dict) -> "CandidateDispatch":
        """
        Parse from FLAT business-state dict (7 required fields).
        This is the internal representation used by GuardPipeline/HSO.
        """
        return cls(
            primary=d["primary"],
            support=tuple(d["support"]),
            crew=d["crew"],
            engineer=d["engineer"],
            escalation=d["escalation"],
            actions=tuple(d["actions"]),
            confidence=d["confidence"],
        )

    def to_dict(self) -> dict:
        """
        Serialize to FLAT business-state dict.
        Internal GuardPipeline/HSO uses flat dicts.
        """
        return {
            "primary": self.primary,
            "support": list(self.support),
            "crew": self.crew,
            "engineer": self.engineer,
            "escalation": self.escalation,
            "actions": list(self.actions),
            "confidence": self.confidence,
        }


# ── CaseIdentity ──────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class CaseIdentity:
    case_uid: str
    legacy_order_id: str
    source_family: str
    native_report_number: str
    source_fingerprint: str

    def __str__(self) -> str:
        return self.case_uid


# ── SchemaValidationError / SchemaValidationResult ─────────────────────────────
class SchemaValidationError(Exception):
    """
    SCHEMA_ERROR in the SINGLE_RAW parser.
    Raised when an LLM output dict violates the strict schema:
    - unknown field names (including aliases)
    - type mismatches (no coercion performed)
    """
    def __init__(self, code: str, message: str, field: str | None = None,
                 raw_value=None, allowed: tuple | None = None):
        super().__init__(message)
        self.code = code        # e.g., "UNKNOWN_FIELD", "TYPE_MISMATCH"
        self.message = message
        self.field = field
        self.raw_value = raw_value
        self.allowed = allowed  # e.g., ("str",) or frozenset({...})


@dataclass(frozen=True)
class SchemaValidationResult:
    """
    Result of strict SINGLE_RAW parsing.
    is_valid == True means the CandidateDispatch is schema-compliant.
    schema_errors is non-empty on any violation.
    """
    candidate: CandidateDispatch | None
    schema_errors: tuple[SchemaValidationError, ...] = field(default_factory=tuple)

    @property
    def is_valid(self) -> bool:
        return self.candidate is not None and len(self.schema_errors) == 0


# ── ExecutionStatus ───────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ExecutionStatus:
    converged: bool
    stop_reason: str
    fallback_reason: str
    iteration_count: int
    latency_ms: float


# ── VerificationContext ────────────────────────────────────────────────────────
@dataclass(frozen=True)
class VerificationContext:
    """
    Explicit context for deterministic verification.
    Derived from the actual read-only memory_context input.
    NOT hardcoded to "new" / 0.
    """
    recall_source: str = "new"
    history_count: int = 0
    memory_provenance: str = ""

    @classmethod
    def from_memory_context(cls, memory_context: dict | None) -> "VerificationContext":
        """
        Derive VerificationContext from the actual memory_context argument.
        Phase-1.1: this replaces the hardcoded "new" / 0 values.
        """
        if not memory_context:
            return cls(recall_source="new", history_count=0, memory_provenance="")

        recall_source = memory_context.get("recall_source", "new")
        records = memory_context.get("records", [])
        history_count = len(records) if records else 0

        # Provenance description
        if recall_source == "new":
            memory_provenance = "no recall — new incident"
        elif history_count > 0:
            memory_provenance = f"recall from {history_count} historical record(s)"
        else:
            memory_provenance = f"recall_source={recall_source}"

        return cls(
            recall_source=recall_source,
            history_count=history_count,
            memory_provenance=memory_provenance,
        )

    @classmethod
    def from_dispatch_metadata(cls, dispatch_dict: dict) -> "VerificationContext":
        """Reconstruct context from dispatch metadata dict."""
        return cls(
            recall_source=str(dispatch_dict.get("recall_source", "new")),
            history_count=len(dispatch_dict.get("recall_records", [])),
            memory_provenance=dispatch_dict.get("recall_source", "new"),
        )


# ── GuardPatch ────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class GuardPatch:
    source: str
    rule_id: str
    field: str
    old_value: object
    new_value: object
    reason: str


# ── RuleVerdict (epistemic outcomes) ──────────────────────────────────────────
# Three epistemic outcomes for a deterministic safety predicate:
#   PASS:            antecedent is satisfied (e.g., required field present, check passes)
#   FAIL:            antecedent is violated (e.g., required field present, check fails)
#   NOT_EVALUABLE:   required antecedent is MISSING_UNKNOWN — cannot determine PASS/FAIL
RuleVerdict = Literal["PASS", "FAIL", "NOT_EVALUABLE"]


# ── VerificationResult ────────────────────────────────────────────────────────
@dataclass(frozen=True)
class VerificationResult:
    hard_violations: tuple[str, ...]
    review_flags: tuple[str, ...]
    # overall reflects hard_violations + review_flags; NOT_EVALUABLE maps to NOT_APPLICABLE
    overall: Literal["PASS", "FAIL", "WARN", "NOT_APPLICABLE"]
    requires_review: bool
    details: dict  # pid -> {"verdict": RuleVerdict, ...}

    @property
    def has_hard_violations(self) -> bool:
        return len(self.hard_violations) > 0


# ── RouteDecision ─────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class RouteDecision:
    route: Literal["ACCEPT", "REVIEW", "TARGETED_REPLAN", "ESCALATE", "EXECUTION_RECOVERY"]
    reason: str
    hard_violations: tuple[str, ...] = field(default_factory=tuple)
    review_flags: tuple[str, ...] = field(default_factory=tuple)


# ── GuardedCandidate ──────────────────────────────────────────────────────────
@dataclass(frozen=True)
class GuardedCandidate:
    candidate: CandidateDispatch
    patches: tuple[GuardPatch, ...]
    original: CandidateDispatch
    errors: tuple[GuardError, ...] = field(default_factory=tuple)


# ── GenerationTrace ───────────────────────────────────────────────────────────
@dataclass(frozen=True)
class GenerationTrace:
    model: str
    provider: str
    raw_output_file: str
    parse_status: str
    parsed_action: str
    iterations: int
    read_only_tool_calls: tuple[str, ...]
    stop_reason: str
    latency_ms: float
    token_usage: dict = field(default_factory=dict)
    # Phase-1.3: structured schema errors from SINGLE_RAW parser
    schema_errors: tuple[str, ...] = field(default_factory=tuple)


# ── SINGLE_RAW Schema ─────────────────────────────────────────────────────────
# Epistemic contract for single-record structured generation (Phase-1.3 Gate fix).
# Used by CandidateGeneratorAdapter in SINGLE_RAW mode (no tool calls).
@dataclass(frozen=True)
class SingleRawOutput:
    """
    Output schema for SINGLE_RAW mode: single-record structured generation
    with NO tool-calling, NO ReAct loop — direct JSON output only.

    Contract invariants:
    1. NO tool-calling instructions in the prompt
    2. Output is a single JSON object — no markdown code blocks
    3. primary may be null if dispatch cannot be determined
    """
    primary: str | None   # OCC_xxx or null
    support: tuple[str, ...]
    crew: str             # CREW_xxx
    dispatch: str         # dispatch description
    final_dispatch: str   # final dispatch description


# ── GenerationResult ──────────────────────────────────────────────────────────
@dataclass(frozen=True)
class GenerationResult:
    candidate: CandidateDispatch | None
    execution_status: ExecutionStatus
    verification_context: VerificationContext
    trace: GenerationTrace
    mode: str = "SINGLE_RAW"
    # Freeze-1: raw output tracking for schema tests
    raw_output: str = ""
    parse_error: str = ""
    schema_error: str = ""

    @property
    def is_valid(self) -> bool:
        return self.candidate is not None and self.schema_error == ""

    @property
    def final_dispatch(self) -> "CandidateDispatch | None":
        """Alias for candidate — both point to the same flat dispatch object."""
        return self.candidate
