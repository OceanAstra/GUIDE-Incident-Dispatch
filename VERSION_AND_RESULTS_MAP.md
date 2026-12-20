# Version, Tables, Figures, and Results Traceability Map

The archived assets in `paper_assets/` link each result to its algorithm version, data source and verification script. Asset identifiers follow the original release; the current manuscript uses its own numbering.

## 1. Algorithm versions

| Label | Directory | Role |
|---|---|---|
| **Base (`frozen vNext`)** | `src/frozen_for_reported_RQs/` | Produced all historical RQ1, RQ2A, RQ2B (factorial study), RQ3, RQ4, and R25 metrics. |
| **Hardened (`R26 v2`)** | `src/R26_v2_release/` | Post-freeze security hardening (fixes F1–F5 + F2b state isolation). Verified by its own 22+9+219+241 regression suite; reported separately from historical RQ results. |
| **Final GUIDE engine (R27)** | `src/R27_release/` | R26 plus three P5 corrections; 219-candidate replay and final validation archived separately. |
| `R26 v1` | *excluded* | Intermediate build with 1/9 isolation checks passed; superseded by the hardened version. |

## 2. Paper Tables (`paper_assets/tables/`)

| File | Content | Version | Primary Data Source | Verification Command |
|---|---|---|---|---|
| `T1_rules_truth_table.tex` | As-implemented P1–P7 semantics & R26 v2 diff | `frozen` + `R26 v2` | `rules_fallback.py`, `verification_adapter.py`, `guard_pipeline.py` | `python3 scripts/run_r26_regression.py` |
| `T2_rq1_overall_and_sensitivity.tex` | RQ1 N=60 frozen (`7→0`), Holm m=7, corrected severity (`25→0`, `18/60`) | `frozen vNext` | `results/frozen_outputs/RQ1_stats.json`, `data/historical_audit/audit_20261103/json/experiment_recompute.json` | `python3 scripts/reproduce_tables.py` |
| `T3_rq2_ablation_and_r24.tex` | RQ2A primary three-arm ablation (combined component changes) + auxiliary factorial study (`99/120` parsed, `5/4/8/5` ITT, Holm `p=1.0`) | `frozen vNext` | `results/frozen_outputs/paired_tests.json`, `data/evaluation/RQ2_120runs/all_120_runs.jsonl` | `python3 scripts/reproduce_tables.py` |
| `T4_rq3_epistemic_and_overhead.tex` | 60/60 `NOT_EVALUABLE→REVIEW`, self-audit and telemetry counterfactuals, 1,200-trial post-processing latency (`0.945/1.033 ms`) | `frozen vNext` | `results/frozen_outputs/RQ3_latency_stats.json`, `data/evaluation/RQ3/latency_trials.csv` | `python3 scripts/reproduce_tables.py` |
| `T5_baselines_comparison.tex` | 6-method comparison (A, A', SC, ReAct, LLM-Judge, GUIDE C) | `frozen vNext` | `data/historical_audit/figure_tables/F2_cost_safety.csv`, `Latest_Research_Summary` | `python3 scripts/generate_paper_assets.py` |
| `T6_cross_model_evidence_integrity.tex` | Cross-model evidence audit (M3 native, Haiku-A native / B&C reused, M2.7 13/8/1 P2-only, DeepSeek R24) | `frozen vNext` | `data/historical_audit/figure_tables/F4_three_model.csv`, `paired_tests.json` | `python3 scripts/generate_paper_assets.py` |
| `T7_r25_and_r26_v2_hardening.tex` | Contract tests (including 3/30 P7 findings) & R26 v2 (`22/22`, `9/9`, `219/219`, `10→0`) | `frozen` + `R26 v2` | `data/evaluation/R25_guard_router/`, `data/evaluation/R26_safety_regression/` | `python3 scripts/run_r26_regression.py` |

## 3. Paper Figures (`paper_assets/figures/`, PDF + 300-DPI PNG)

| File | Description | Interpretation notes |
|---|---|---|
| `F1_cost_safety_plane` | Provider calls vs. hard violation rate (+ Self-Consistency & G3 rerun band) | Clean spacing, Wilson 95% CIs, explicit G3 variance band |
| `F2_r24_four_arm_ablation` | Factorial study breakdown of Parse/Schema failures (21) vs. POST hard violations (1) | Separates overall failure from hard violations |
| `F3_abstention_counterfactuals` | (a) Self-audit without 3rd verdict; (b) Evidence-injected G4 `NOT_EVALUABLE` collapse | High-contrast labels, zero overlap |
| `F4_guarantee_boundary_matrix` | P1–P7 Detection vs. Deterministic Repair vs. Shift Robustness vs. R26 v2 Hardening | Rule coverage by implementation version |
| `F5_perturbation_dose_response` | Prompt-level truncation `1000→600→300` (`11→13→18/60`) + G2/reorder reference lines | Separates prompt-level grounding from KB-retrieval baseline |

## 4. Final GUIDE engine

`src/R27_release/` retains the R26 safety hardening and restores the emergency-crew requirement at severity >= 4. The historical Base and R26 directories and their reported results remain unchanged. The web console and live runner use the final GUIDE engine; historical sources are retained solely for reproducibility.

```sh
python3 -I scripts/replay_r27.py --pkg . --version r27 --out /tmp/guide_r27_replay.csv
```

The 219 archived candidates comprise 60 RQ1 outputs, 99 parsed R24 outputs and 60 R25 locked fixtures; they are not 219 independent incidents. R27 restores strict P5 compliance (11 to 0 versus R26), retains 22/22 boundary outcomes and has identical routing to R26 on the 219 candidates. Seven candidates retain hard violations under R27's own verifier (P4: 1; P7: 6). Historical mechanism comparisons use their original evaluation configuration. Archived evidence and limitations are in `data/evaluation/R27/`.


| Evidence | Version / location |
|---|---|
| Fixed-input mechanism comparison (40 to 1) | Base; `data/evaluation/R27/initial_refinement/data/mechanism_comparison.csv` |
| P5, boundary, idempotency, isolation and timing | R27 vs historical versions; `data/evaluation/R27/final_validation/data/` |
