# Changelog

All notable releases of `GUIDE-Incident-Dispatch` are documented here.

## [Unreleased]
### Documentation
- Align public terminology with the current manuscript, streamline the demo guide and clarify evidence scope.
- Preserve historical source, data, interfaces and release metadata.

## [1.0.0] - 2026-11-29
### Added
- **Version-separated deterministic engines**: `src/frozen_for_reported_RQs/` (`frozen vNext`, byte-verified against `expected_tables/frozen_source_hashes.json`) and `src/R26_v2_release/` (`R26 v2`, closing boundary paths `F1–F5` plus shared-instance state isolation `F2b`).
- **Audited standard-cited knowledge base (`kb/`)**: 50 certified occupations, 44 fault-to-occupation mapping rules, 76 engineering counterexamples, 4 canonical crew templates, 7 equipment failure taxonomies, and 20 reference experience cases under CC BY 4.0 (`kb/LICENSE`).
- **Public PHMSA evaluation suite (`data/`)**: 9,616 processed public PHMSA records (with contact strings redacted), 60 stratified RQ1 benchmark traces, 120 R24 four-arm traces, R25/R26 validation logs, and extended RQ3/RQ4 raw evidence (`data/evaluation/extended_rq_evidence/`).
- **Standalone live LLM runner (`scripts/run_live_guide.py`)**: Zero-dependency CLI supporting OpenAI- and Anthropic-compatible APIs (plus `--dry-run`) on new incident narratives.
- **5-view Industrial-Light Web Console (`web_console/`)**: Vue 3 + FastAPI interactive platform covering Dispatch Console (60 cases + `vNext`/`R26 v2` switcher), Rules KB, Role Registry (with 7-axis capability radar), Case Library, and Audit Log.
- **Automated CI (`ci.yml`) & Cryptographic Manifest (`SHA256SUMS.txt`)**: Continuous offline verification of statistical recomputation, smoke tests, R26 regressions, latency/router tests, and live-runner dry run.
