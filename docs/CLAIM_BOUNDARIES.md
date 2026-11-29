# Claim Boundaries & Non-Claims (Paper & Artifact Integrity Guide)

## Claims Supported by Evidence
1. **Deterministic post-generation enforcement**: On rules with explicit repair paths (P2, P5, conditional P1), `GuardPipeline` resolves observed violations (`7/7` in RQ1 frozen; `25/25` in synchronized corrected-severity sensitivity) with zero additional LLM calls and full `GuardPatch` provenance.
2. **Null confirmatory effect of generation-side enrichment (R24)**: Across 120 real DeepSeek-V4.1-Flash generations (`99/120` parsed), neither grounding (`H_G`) nor explicit rule instruction (`H_I`) produced a statistically significant improvement on POST ITT `invalid-or-hard` failures (both Holm `p = 1.0`).
3. **Evidence-driven three-valued abstention**: Missing process-safety fields trigger `NOT_EVALUABLE` (`60/60`) and conservative `REVIEW` routing; injecting provenance evidence eliminates `NOT_EVALUABLE` (`30→0`), whereas removing the 3rd verdict causes `40–100%` false-positive `FAIL` self-audits.
4. **Repair-path coverage as the binding guarantee constraint**: P4 is exhaustively detected but lacks a deterministic repair stage, causing `18.3–33.3%` pass-through under shift/truncation even when covering occupations exist in the KB.
5. **Versioned safety hardening (`R26 v2`)**: Fixes 5 fail-open boundary defects and 1 instance-state leak (`22/22`, `9/9`, `219/219`, `10→0` unsafe `ACCEPT` on 241 historical+targeted candidates).

## Claims That Must Never Be Made
- Do **not** claim grounding or instruction significantly improves outcomes (R24 Holm `p = 1.0`).
- Do **not** claim `120/120` R24 generations parsed (`99/120` parsed; `21` parse/schema failures).
- Do **not** claim three-model full-pipeline universality (Haiku-4 B/C reused M3; M2.7 parsed `13/8/1` with P2-only A/B).
- Do **not** present `0.945 ms` post-processing latency as end-to-end LLM latency.
- Do **not** present `expected_primary` rule-derived labels as independent human expert ground truth or claim `CORR > 0.9`.
- Do **not** backfill historical RQ1–RQ3 metrics as outputs of `R26 v2` or claim zero industrial risk.
