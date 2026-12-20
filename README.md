# GUIDE: Towards Reliable and Verifiable Agent-Based Incident Dispatch for Oil and Gas Pipelines

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/)
[![Offline Verification](https://img.shields.io/badge/offline%20core-verified-brightgreen.svg)](#reproducibility-matrix)
[![Web Console](https://img.shields.io/badge/web%20console-Vue%203%20%2B%20FastAPI-005eb8.svg)](#interactive-web-console)
[![License: MIT](https://img.shields.io/badge/code%20license-MIT-green.svg)](LICENSE)
[![KB License: CC BY 4.0](https://img.shields.io/badge/KB%20license-CC%20BY%204.0-lightgrey.svg)](kb/LICENSE)

Official code, audited standard-cited knowledge base, public PHMSA benchmark suite, standalone live LLM runner, the final GUIDE safety engine, and 5-view interactive advisory web console for **GUIDE** (*Grounded, Uncertainty-aware Incident Dispatch with Enforcement*).

![GUIDE Architecture](assets/architecture.png)

---

## Key capabilities

- **Grounded drafting:** One LLM call produces a structured dispatch proposal using 50 occupation profiles, 44 mapping rules, 76 engineering counterexamples and four crew templates.
- **Deterministic repair:** The Guard applies supported staffing and structural rules and records each edit. The historical Base microbenchmark records a median local verification and repair time of 0.945 ms.
- **Evidence-aware verification:** Seven safety rules (P1–P7) return `PASS`, `FAIL` or `NOT_EVALUABLE`. Missing evidence remains visible for review.
- **Boundary safety:** The hardened version improves identifier checks, required staffing, crew validation and state isolation. Unsafe `ACCEPT` outcomes fell from 10 to 0 in the 241-candidate evaluation.
- **Interactive review:** The Vue 3 and FastAPI console presents proposals, repairs, rule verdicts and approval steps while retaining dispatcher authority.

## Final refined version (R27)

`src/R27_release/` retains the R26 safety hardening and restores the emergency-crew requirement at severity >= 4. The historical Base and R26 directories and their reported results remain unchanged. The web console and live runner use the final GUIDE engine; historical sources are retained solely for reproducibility.

```sh
python3 -I scripts/replay_r27.py --pkg . --version r27 --out /tmp/guide_r27_replay.csv
```

The 219 archived candidates comprise 60 RQ1 outputs, 99 parsed R24 outputs and 60 R25 locked fixtures; they are not 219 independent incidents. R27 restores strict P5 compliance (11 to 0 versus R26), retains 22/22 boundary outcomes and has identical routing to R26 on the 219 candidates. Seven candidates retain hard violations under R27's own verifier (P4: 1; P7: 6). Historical mechanism comparisons use their original evaluation configuration. Archived evidence and limitations are in `data/evaluation/R27/`.

The fixed-input Base mechanism comparison reduced candidates with hard violations from 40/219 (raw and verification-only) to 1/219 (repair plus verification), with no newly introduced hard violations. Final R27 validation recorded 219/219 archived-candidate idempotency and state isolation, with only 11 expected crew changes relative to R26. Full-chain median latency was 2.226 ms for R27 and 2.494 ms for R26 in the initial timing session; see the archived retest and boundary conditions.

## Interactive Web Console

GUIDE ships a complete 5-view advisory console (`web_console/`) wired directly to the final GUIDE engine over all **60 stratified PHMSA RQ1 incidents** and the full audited knowledge base:

Historical interface screenshots are retained in `assets/` for reference.

**Included Modules**:
1. **Dispatch Console**: 60-case PHMSA switcher, 5-stage pipeline hub, traceable repair records, P1–P7 tri-state matrix, synthetic counterfactual telemetry probe (`SYNTHETIC_PROBE`), and locked 3-step operator approval gate.
2. **Rules KB**: Interactive P1–P7 policy inspector, 44 standard-cited fault-to-occupation mapping rules, and 76 engineering counterexamples.
3. **Role Registry**: 50 pipeline occupation profiles (12 domains + 7-axis capability radar), 4 canonical crews, and 7 equipment failure taxonomies.
4. **Case Library**: 9,616-record PHMSA family distribution, 60-incident RQ1 explorer with one-click loading, and 20 curated experience cases.
5. **Audit Log**: Live operator session ledger, field-level repair records, and downloadable `GUIDE-AUDIT-TRACE-1` JSON bundles.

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

`scripts/run_live_guide.py` uses the final GUIDE engine and supports standard LLM API protocols. Offline verification requires no credentials.

```bash
python3 scripts/run_live_guide.py --dry-run
```

For live generation, configure your own `GUIDE_API_KEY`, `GUIDE_BASE_URL` and `GUIDE_MODEL` in your local environment. Select the provider protocol using `--provider`; see `--help` for incident inputs. Never commit credentials.

### 2. Offline Verification & Paper Asset Reproduction (0 API Keys)

```bash
# Recompute RQ1, RQ2 (factorial study), and RQ3 statistics from archived outputs (14/14 checks)
python3 scripts/reproduce_tables.py

# End-to-end offline smoke test on 6 PHMSA demo cases (base + hardened versions)
python3 scripts/smoke_test.py

# Verify hardened-version boundary regressions, state isolation, and replay parity (7/7 checks)
python3 scripts/run_r26_regression.py

# Re-run 1,200-trial local post-processing latency benchmark & 5-branch synthetic router tests
python3 scripts/measure_latency_and_router.py

# (Optional) Regenerate publication LaTeX tables and 300-DPI figures
python3 -m pip install -r requirements.txt
python3 scripts/generate_paper_assets.py
```

---

## Experimental results

| Research question | Finding |
|---|---|
| RQ1 — Enforcement | Repair reduced hard violations from 7/60 to 0/60. Synchronized severity replay reduced 25/60 to 0/60; mismatched rule versions left 18/60. |
| RQ2 — Components | Direct, Grounded and GUIDE produced 14/30, 4/30 and 0/30 hard violations. The separate factorial study (120 traces) found no significant independent grounding or instruction effect on overall failure (Holm p = 1.0). |
| RQ3 — Missing evidence | All 60 incomplete cases were routed to REVIEW. Synthetic telemetry resolved P1/P7 unknown verdicts in 30/30 cases; 9/30 retained P4 violations. |
| RQ4 — Efficiency and robustness | GUIDE used one LLM call per case and 0.945 ms median local post-processing. Instruction prompting also achieved 0/30 hard violations; ReAct achieved 0/24 among non-empty outputs, with six empty outputs. Residual stress-test violations were concentrated in P4. |
| Boundary safety | The hardened version passed 22/22 boundary, 9/9 isolation and 219/219 replay checks; unsafe ACCEPT fell from 10 to 0 across 241 candidates. |

The primary LLM (MiniMax-M3) supports the main experiments; the auxiliary LLM (DeepSeek-V4.1-Flash-1017) supports the factorial study; the evaluation LLM (Claude Haiku-4) supports supplementary generation and judging. Model configurations and evidence scope are described in the [research guide](docs/CLAIM_BOUNDARIES.md).

## Reproducibility matrix

| Study | Evidence and entry point |
|---|---|
| Enforcement and severity replay | `data/evaluation/RQ1_60cases/`, `scripts/reproduce_tables.py` |
| Factorial study | `data/evaluation/RQ2_120runs/`, `scripts/reproduce_tables.py` |
| Missing evidence and baseline comparisons | `data/evaluation/extended_rq_evidence/` |
| Local latency and routing | `scripts/measure_latency_and_router.py` |
| Contract and boundary tests | `data/evaluation/R25_guard_router/`, `scripts/run_r26_regression.py` |
| R27 final validation | `data/evaluation/R27/`, `scripts/replay_r27.py` |
| New incident generation | `scripts/run_live_guide.py` |

The [version and results map](VERSION_AND_RESULTS_MAP.md) links archived assets to their evidence. These assets retain their original filenames and historical numbering; the current manuscript uses its own figure and table order.

## Algorithm versions and repository layout

This repository preserves the **base version** (`frozen vNext`) (`src/frozen_for_reported_RQs/`, verified byte-for-byte against `expected_tables/frozen_source_hashes.json`) separately from the **hardened version** (`R26 v2`) (`src/R26_v2_release/`, recommended for interactive evaluation). The final refined version is preserved separately in `src/R27_release/`. `scripts/a2_bootstrap.py` binds paths cleanly in memory at runtime across Linux, macOS, and Windows.

```text
GUIDE-Incident-Dispatch/
├── assets/                        # Architecture & live web console visuals
├── src/
│   ├── frozen_for_reported_RQs/   # Base engine (RQ1–RQ4 and contract tests)
│   ├── R26_v2_release/            # Hardened engine (boundary checks and state isolation)
│   └── R27_release/               # Final GUIDE engine
├── web_console/
│   ├── backend/                   # FastAPI server wired to live GUIDE Python engines
│   └── frontend/                  # 5-view Industrial-Light Vue 3 advisory console
├── kb/                            # CC BY 4.0 audited KB (50 roles, 44 rules, 76 counterexamples, 4 crews, 20 cases, equipment)
├── data/
│   ├── phmsa_corpus/              # 9,616 redacted public PHMSA records + parser
│   ├── demo/                      # 6 standalone demo cases
│   ├── evaluation/                # Core evaluation, factorial study, contract and boundary tests
│   └── historical_audit/          # Corpus/KB/semantics audits & figure tables
├── results/frozen_outputs/        # Archived machine-readable RQ1–RQ3 outputs
├── scripts/                       # Offline verification, live LLM runner, asset generator
├── paper_assets/                  # Archived LaTeX tables & 300-DPI figures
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
  year    = {2026},
  note    = {Research manuscript}
}
```
