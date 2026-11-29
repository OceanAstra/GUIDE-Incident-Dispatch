# As-Implemented P1–P7 Safety Rules Truth Table

Derived directly from `constitution/rules_fallback.py`, `vnext_source/verification_adapter.py`, `vnext_source/guard_pipeline.py`, and `core/hso_override.py`.

| Rule | Trigger & Condition | Deterministic Repair Stage | `frozen vNext` | `R26 v2` |
|---|---|---|---|---|
| **P1** | `pressure_ratio >= 0.85` → `OCC_001`; `has_ffs_trigger` → `OCC_014`; welding (`OCC_008/009`) → `OCC_037` | Static HSO (Stage 6) for welding & observed pressure/FFS | `NOT_EVALUABLE` when pressure/FFS missing (60/60) | Unchanged |
| **P2** | `severity >= 4` → `REQUIRED/CRITICAL`; `severity == 5` → `OCC_029` & `OCC_030` | `P2_deterministic_guard` (Stage 2) + HSO (Stage 6) | Repaired 7/7 (RQ1), 4/4 (RQ2) | Unchanged |
| **P3** | Dispatch must specify a primary occupation (not external license verification) | None (never auto-fills primary) | Only failed if both `primary` and `support` empty | **F1**: empty `primary` → `FAIL (PRIMARY_REQUIRED)` |
| **P4** | `primary`'s `fault_coverage` must contain incident `fault_type` | None deterministic (`fault_mapping` heuristic only when `confidence_base >= 0.85`) | Empty `primary` short-circuited to `PASS` | Empty `primary` → `NOT_EVALUABLE` (rejected by P3); **auto-repair remains open** |
| **P5** | `severity >= 4` → `CREW_EMERGENCY` | Static HSO (Stage 6) | Prefix match accepted `CREW_EMERGENCY_01` | **F3**: exact membership in 4 canonical crew IDs |
| **P6** | `recall_source == "new"` and `confidence > 0.9` | None (warning flag only) | `WARN` → `review_flags` in formal adapter | Unchanged |
| **P7** | 76 B-grade counterexamples (`primary` hit → `FAIL`, `support` hit → `WARN`) | None (detection + routing only) | Whole-rule `NOT_EVALUABLE` if `pressure_ratio` missing (F4); adapter dropped `FAIL` (F5) | **F4/F5**: per-rule 3-state evaluation; definite `FAIL` wins over `UNKNOWN` and enters `hard_violations` |

## GuardPipeline Fixed 7-Stage Execution Order (`guard_pipeline.py`)

1. `escalation_normalization` (fatal `MALFORMED_ESCALATION` short-circuits to `ESCALATE`)
2. `p2_deterministic_guard` (severity 4/5 escalation & mandatory `OCC_029/OCC_030`)
3. `structural_normalization` (deduplicate `support`, remove `primary` from `support`)
4. `ontology_integrity` (`PRE_RAW` check active by default in `R26 v2`, non-fatal → `EXECUTION_RECOVERY`)
5. `fault_mapping` (heuristic primary override only if `confidence_base >= 0.85`)
6. `hso` (`StaticHSOAdapter`: crew override, mandatory severity-5 roles, welding→`OCC_037`, observed pressure/FFS)
7. `final_structural_check` (+ `POST_GUARD` ontology integrity check in `R26 v2`)

## Router Priority Order (`router.py`)

1. Fatal guard errors (`MALFORMED_ESCALATION`, `SCHEMA_ERROR`) or missing verification → `ESCALATE`
2. Ontology integrity errors (`INVALID_*`) or non-converged execution → `EXECUTION_RECOVERY`
3. Remaining hard violations (`verification.has_hard_violations`) → `TARGETED_REPLAN`
4. Any review flags (`P6/P7 WARN` or `NOT_EVALUABLE`) → `REVIEW`
5. All checks clear → `ACCEPT`
