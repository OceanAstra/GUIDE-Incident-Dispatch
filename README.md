# GUIDE: Towards Reliable and Verifiable Agent-Based Incident Dispatch for Oil and Gas Pipelines

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/)
[![Offline Verification](https://img.shields.io/badge/offline%20core-verified-brightgreen.svg)](#reproducibility-matrix)
[![Web Console](https://img.shields.io/badge/web%20console-Vue%203%20%2B%20FastAPI-005eb8.svg)](#interactive-web-console)
[![License: MIT](https://img.shields.io/badge/code%20license-MIT-green.svg)](LICENSE)
[![KB License: CC BY 4.0](https://img.shields.io/badge/KB%20license-CC%20BY%204.0-lightgrey.svg)](kb/LICENSE)

Official code, audited standard-cited knowledge base, public PHMSA benchmark suite, standalone live LLM runner, version-separated safety engines (`frozen vNext` and `R26 v2`), and 5-view interactive advisory web console for **GUIDE** (*Grounded, Uncertainty-aware Incident Dispatch with Enforcement*).

![GUIDE Architecture](assets/architecture.png)

---

## Key Capabilities

- **Single-Shot Grounded Drafting**: Converts free-text pipeline incident reports into structured dispatch proposals in **1 LLM call** using standard-cited domain grounding (50 occupations, 44 rules, 76 counterexamples, 4 canonical crews).
- **Sub-Millisecond Deterministic Safety Guarding (`GuardPipeline`)**: Enforces mandatory command, HSE, crew, and structural invariants in **0.945 ms** median local overhead, logging every automated field edit as an immutable `GuardPatch` record.
- **Three-Valued Runtime Verification (`P1–P7`)**: Evaluates every plan into `PASS`, `FAIL`, or `NOT_EVALUABLE`, deferring incomplete field reports conservatively to human review rather than guessing missing telemetry.
- **Hardened Release (`R26 v2`)**: Closes five invalid-input pass-through paths (`F1–F5`) and enforces call-local state isolation (`F2b`), reducing unsafe `ACCEPT` outcomes from **10 to 0** across 241 candidates.
- **Human-in-the-Loop Web Console**: Pairs a live FastAPI engine with a 5-view Vue 3 Industrial-Light HMI console where human dispatchers always retain final command authority.

---

## Interactive Web Console

GUIDE ships a complete 5-view advisory console (`web_console/`) wired directly to both `frozen vNext` and `R26 v2` engines over all **60 stratified PHMSA RQ1 incidents** and the full audited knowledge base:

| Dispatch & Guard Workspace (Page 01) | Safety Gate & Human Signoff (Page 02) |
| :---: | :---: |
| ![Dispatch Console Page 01](assets/web_console_dispatch.png) | ![Dispatch Console Page 02](assets/web_console_safety.png) |

**Included Modules**:
1. **Dispatch Console**: 60-case PHMSA switcher, `frozen vNext` / `R26 v2` engine toggle, 5-stage pipeline hub, traceable `GuardPatch` diffs, P1–P7 tri-state matrix, synthetic counterfactual telemetry probe (`SYNTHETIC_PROBE`), and locked 3-step operator approval gate.
2. **Rules KB**: Interactive P1–P7 policy inspector, 44 standard-cited fault-to-occupation mapping rules, and 76 engineering counterexamples.
3. **Role Registry**: 50 certified pipeline occupations (12 domains + 7-axis capability radar), 4 canonical crews, and 7 equipment failure taxonomies.
4. **Case Library**: 9,616-record PHMSA family distribution, 60-incident RQ1 explorer with one-click loading, and 20 curated experience cases.
5. **Audit Log**: Live operator session ledger, field-level `GuardPatch` diff cards, and downloadable `GUIDE-AUDIT-TRACE-1` JSON bundles.

```bash
# Terminal 1: Start FastAPI backend (port 8765)
python3 -m pip install -r web_console/backend/requirements.txt
python3 web_console/backend/server.py

# Terminal 2: Start Vue 3 frontend (port 5176)
cd web_console/frontend
npm install
npm run dev
```

Open `http://localhost:5176` (or run `npm run build` in `web_console/frontend` and open `http://127.0.0.1:8765` directly).

---

## Quick Start

### 1. Run GUIDE on Any New Incident (Live LLM Runner)

`scripts/run_live_guide.py` uses Python stdlib only and supports any **OpenAI-compatible** (DeepSeek, Qwen, OpenAI, vLLM/Ollama) or **Anthropic-compatible** (Claude, MiniMax) API endpoint:

```bash
# Offline end-to-end pipeline check (0 API keys)
python3 scripts/run_live_guide.py --dry-run --engine r26_v2

# Live run on a new incident with your own API key
export GUIDE_API_KEY="your-api-key"
python3 scripts/run_live_guide.py \
  --provider openai \
  --base-url https://api.deepseek.com/v1 \
  --model deepseek-chat \
  --engine r26_v2 \
  --fault-type FAULT_LEAK --severity 5 --commodity "NATURAL GAS" \
  --narrative "High-pressure transmission pipeline corrosion leak reported near valve station."
```

### 2. Offline Verification & Paper Asset Reproduction (0 API Keys)

```bash
# Recompute RQ1, RQ2 (R24 4-arm), and RQ3 statistics from archived outputs (14/14 checks)
python3 scripts/reproduce_tables.py

# End-to-end offline smoke test on 6 PHMSA demo cases (frozen vNext + R26 v2)
python3 scripts/smoke_test.py

# Verify R26 v2 boundary regressions, state isolation, and replay parity (7/7 checks)
python3 scripts/run_r26_regression.py

# Re-run 1,200-trial local post-processing latency benchmark & 5-branch synthetic router tests
python3 scripts/measure_latency_and_router.py

# (Optional) Regenerate publication LaTeX tables and 300-DPI figures
python3 -m pip install -r requirements.txt
python3 scripts/generate_paper_assets.py
```

---

## Key Experimental Results

| Research Question | Headline Verified Finding |
|---|---|
| **RQ1 (Enforcement & Alignment)** | Eliminates **7/7** baseline pre-guard hard violations ($p=0.0156$, 20 cases / 29 logged patches) and **25/25** unified volumetric severity violations ($p=5.96\times 10^{-8}$, 35 cases / 97 patches) with zero unlogged edits; desynchronized guard leaves 18/60 residual violations. |
| **RQ2 (Prompts vs. Guarding)** | KB grounding reduces overall violations in MiniMax-M3 (**46.7% → 13.3%**, eliminating 11/30 P4 mismatches while leaving 4/4 P2 omissions); independent 120-trace four-arm study (DeepSeek-V4.1-Flash) observes no statistically significant standalone prompt effect on POST ITT failure (Holm $p=1.0$). |
| **RQ3 (Missing-Data Safety)** | Three-valued verification cuts LLM self-audit false alarms from **40.0%** (neutral prompt) and **100.0%** (forced binary) to **0%**, routes **60/60** incomplete real incidents to `REVIEW`, and resolves abstention (**30/30 → 0/30**) when telemetry is supplied. |
| **RQ4 (Efficiency, Stress & R26 v2)** | **1 LLM call** per incident (vs. 4.67 for ReAct, 3.0 for Self-Consistency) at **0.945 ms** median local overhead. Repaired rules maintain **0%** violations under truncation and data shift (residual errors occur only in unguarded P4). Hardened **`R26 v2`** passes **22/22** boundary regressions, **9/9** state-isolation tests, and **219/219** replay checks, cutting unsafe `ACCEPT` from **10 to 0** across 241 candidates. |

---

## Reproducibility Matrix & Paper Asset Index

### Verification Modes

| Experiment / Artifact | Verification Mode | Repository Location |
|---|---|---|
| **RQ1 (60 stratified PHMSA + unified replay)** | Full deterministic replay + statistical recomputation | `data/evaluation/RQ1_60cases/`, `scripts/reproduce_tables.py` |
| **RQ2 R24 (120 DeepSeek four-arm traces)** | Full deterministic replay + paired bootstrap / Holm tests | `data/evaluation/RQ2_120runs/`, `scripts/reproduce_tables.py` |
| **RQ3 Latency (1,200 trials) & 5-Branch Router** | Live offline re-execution | `scripts/measure_latency_and_router.py` |
| **RQ3 Self-Audit (`E3a`), Default Probe (`E3b`), Telemetry (`G4`)** | Archived per-case JSON evidence + figure tables | `data/evaluation/extended_rq_evidence/` |
| **RQ4 Baselines (`E4`, `E5a`, `E5b`, `G5`, `G6`) & Stress (`E7c`, `G2`)** | Archived per-case JSON evidence + figure tables | `data/evaluation/extended_rq_evidence/`, `data/historical_audit/figure_tables/` |
| **R25 Contract & R26 v2 Hardening (`22/22`, `9/9`, `219/219`, `10→0`)** | Live regression replay + archived parity logs | `src/R26_v2_release/`, `scripts/run_r26_regression.py` |
| **New Incident End-to-End Evaluation** | Configurable live LLM runner (OpenAI / Anthropic APIs) | `scripts/run_live_guide.py` |

### Manuscript Figure & Table Cross-Reference

| Manuscript Element | Corresponding Repository File |
|---|---|
| **Figure 1** (GUIDE Architecture) | `assets/architecture.png` |
| **Figure 2** (Two-Page Vue 3 Web Console) | `assets/web_console_dispatch.png`, `assets/web_console_safety.png` |
| **Figure 3** (Missing-Data Abstention & Telemetry Resolution) | `paper_assets/figures/F3_abstention_counterfactuals.pdf` |
| **Figure 4** (Cost–Safety Pareto Plane) | `paper_assets/figures/F1_cost_safety_plane.pdf` |
| **Figure 5** (Perturbation & Data-Shift Dose Response) | `paper_assets/figures/F5_perturbation_dose_response.pdf` |
| **Tables I–V** (P1–P7 Suite, RQ1, RQ2, Baselines, R25/R26) | `paper_assets/tables/T1`–`T7` (`scripts/generate_paper_assets.py`) |

---

## Version Separation & Repository Layout

This repository preserves **`frozen vNext`** (`src/frozen_for_reported_RQs/`, verified byte-for-byte against `expected_tables/frozen_source_hashes.json`) separately from **`R26 v2`** (`src/R26_v2_release/`, recommended for live use). `scripts/a2_bootstrap.py` binds paths cleanly in memory at runtime across Linux, macOS, and Windows.

```text
GUIDE-Incident-Dispatch/
├── assets/                        # Architecture & live web console visuals
├── src/
│   ├── frozen_for_reported_RQs/   # Frozen vNext engine (historical RQ1–RQ4 & R25)
│   └── R26_v2_release/            # Hardened R26 v2 engine (F1–F5 + F2b isolation)
├── web_console/
│   ├── backend/                   # FastAPI server wired to live GUIDE Python engines
│   └── frontend/                  # 5-view Industrial-Light Vue 3 advisory console
├── kb/                            # CC BY 4.0 audited KB (50 roles, 44 rules, 76 counterexamples, 4 crews, 20 cases, equipment)
├── data/
│   ├── phmsa_corpus/              # 9,616 redacted public PHMSA records + parser
│   ├── demo/                      # 6 standalone demo cases
│   ├── evaluation/                # RQ1 (60), RQ2/R24 (120), RQ3, R25, R26 & extended RQ3/RQ4 JSON evidence
│   └── historical_audit/          # Corpus/KB/semantics audits & figure tables
├── results/frozen_outputs/        # Archived machine-readable RQ1–RQ3 outputs
├── scripts/                       # Offline verification, live LLM runner, asset generator
├── paper_assets/                  # Generated IEEE Access LaTeX tables & 300-DPI figures
├── .github/workflows/ci.yml       # Automated offline CI + frontend build check
├── CITATION.cff                   # Machine-readable citation metadata
├── LICENSE                        # MIT License (code) + CC BY 4.0 (`kb/LICENSE`)
├── SECURITY.md                    # Operational scope & vulnerability reporting
├── CHANGELOG.md                   # Release history
└── SHA256SUMS.txt                 # Complete SHA-256 repository integrity manifest
```

---

## Citation

```bibtex
@article{nie2026guide,
  title   = {GUIDE: Towards Reliable and Verifiable Agent-Based Incident Dispatch for Oil and Gas Pipelines},
  author  = {Nie, Liming and Zhang, Hualiang and Yang, Bin and Deng, Yuxuan and Dong, Longlong and Wang, Xiaodong},
  journal = {IEEE Access},
  year    = {2026},
  note    = {Manuscript}
}
```
