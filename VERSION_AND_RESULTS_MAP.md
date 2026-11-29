# Version, Tables, Figures, and Results Traceability Map

Every reported table and figure in `paper_assets/` traces directly to a specific algorithm version, primary data file, and offline verification script.

## 1. Algorithm Versions (Non-Interchangeable)

| Label | Directory | Role |
|---|---|---|
| **`frozen vNext`** | `src/frozen_for_reported_RQs/` | Produced all historical RQ1, RQ2A, RQ2B (R24), RQ3, RQ4, and R25 metrics. |
| **`R26 v2`** | `src/R26_v2_release/` | Post-freeze security hardening (fixes F1–F5 + F2b state isolation). Verified by its own 22+9+219+241 regression suite; **never conflated with historical RQ numbers**. |
| `R26 v1` | *excluded* | Defective intermediate build (instance state leak, 1/9 isolation). Never ship or cite as candidate. |

## 2. Paper Tables (`paper_assets/tables/`)

| File | Content | Version | Primary Data Source | Verification Command |
|---|---|---|---|---|
| `T1_rules_truth_table.tex` | As-implemented P1–P7 semantics & R26 v2 diff | `frozen` + `R26 v2` | `rules_fallback.py`, `verification_adapter.py`, `guard_pipeline.py` | `python3 scripts/run_r26_regression.py` |
| `T2_rq1_overall_and_sensitivity.tex` | RQ1 N=60 frozen (`7→0`), Holm m=7, corrected severity (`25→0`, `18/60`) | `frozen vNext` | `results/frozen_outputs/RQ1_stats.json`, `audit_20261103/json/experiment_recompute.json` | `python3 scripts/reproduce_tables.py` |
| `T3_rq2_ablation_and_r24.tex` | RQ2A historical M3 3-arm (confounded) + RQ2B R24 DeepSeek 4-arm (`99/120` parsed, `5/4/8/5` ITT, Holm `p=1.0`) | `frozen vNext` | `results/frozen_outputs/paired_tests.json`, `data/evaluation/RQ2_120runs/all_120_runs.jsonl` | `python3 scripts/reproduce_tables.py` |
| `T4_rq3_epistemic_and_overhead.tex` | 60/60 `NOT_EVALUABLE→REVIEW`, E3a/E3b/G4 counterfactuals, 1,200-trial post-processing latency (`0.945/1.033 ms`) | `frozen vNext` | `results/frozen_outputs/RQ3_latency_stats.json`, `data/evaluation/RQ3/latency_trials.csv` | `python3 scripts/reproduce_tables.py` |
| `T5_baselines_comparison.tex` | 6-method comparison (A, A', SC, ReAct, LLM-Judge, GUIDE C) | `frozen vNext` | `data/historical_audit/figure_tables/F2_cost_safety.csv`, `Latest_Research_Summary` | `python3 scripts/generate_paper_assets.py` |
| `T6_cross_model_evidence_integrity.tex` | Honest cross-model audit (M3 native, Haiku-A native / B&C reused, M2.7 13/8/1 P2-only, DeepSeek R24) | `frozen vNext` | `data/historical_audit/figure_tables/F4_three_model.csv`, `paired_tests.json` | `python3 scripts/generate_paper_assets.py` |
| `T7_r25_and_r26_v2_hardening.tex` | R25 contracts (+ 3/30 P7 post-lock disclosure) & R26 v2 (`22/22`, `9/9`, `219/219`, `10→0`) | `frozen` + `R26 v2` | `data/evaluation/R25_guard_router/`, `data/evaluation/R26_safety_regression/` | `python3 scripts/run_r26_regression.py` |

## 3. Paper Figures (`paper_assets/figures/`, PDF + 300-DPI PNG)

| File | Description | Key Fix Over Legacy Figures |
|---|---|---|
| `F1_cost_safety_plane` | Provider calls vs. hard violation rate (+ Self-Consistency & G3 rerun band) | Clean spacing, Wilson 95% CIs, explicit G3 variance band |
| `F2_r24_four_arm_ablation` | R24 4-arm stacked breakdown of Parse/Schema failures (21) vs. POST hard violations (1) | Brand-new chart preventing ITT vs. hard-violation conflation |
| `F3_abstention_counterfactuals` | (a) Self-audit without 3rd verdict; (b) Evidence-injected G4 `NOT_EVALUABLE` collapse | High-contrast labels, zero overlap |
| `F4_guarantee_boundary_matrix` | P1–P7 Detection vs. Deterministic Repair vs. Shift Robustness vs. R26 v2 Hardening | Aligned 100% with as-implemented code |
| `F5_perturbation_dose_response` | Prompt-level truncation `1000→600→300` (`11→13→18/60`) + G2/reorder reference lines | Separates prompt-level grounding from KB-retrieval baseline |
