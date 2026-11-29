# License and Data Provenance

## Software Code & Interactive Web Console

- **Scope**: `src/frozen_for_reported_RQs/`, `src/R26_v2_release/`, `scripts/`, and `web_console/`
- **License**: **MIT License** (see [`LICENSE`](LICENSE)).
- Core offline reproduction scripts (`reproduce_tables.py`, `smoke_test.py`, `run_r26_regression.py`) run on the Python standard library only.

## Standard-Cited Domain Knowledge Base (`kb/`)

- **Scope**: 50 certified pipeline occupations (`occupations_kb.json`), 44 standard-cited fault-to-occupation mapping rules (`fault_mapping.json`), 76 engineering counterexamples (`counterexamples.json`), 4 canonical crew templates (`crew_registry.json`), equipment failure taxonomy (`equipment_kb.json`), and 20 reference experience cases (`case_library.json`).
- **License**: **CC-BY-4.0** (authors' original structured compilation referencing published engineering standards: GB 32167-2015, GB 50251-2015, SY/T 6069-2020, SY/T 7037-2016, GB/T 19624-2019, API 1104/1169/579/610/617/618, ISO 9712/15156).

## Incident Corpus — U.S. DOT PHMSA Records (`data/`)

| Item | Value |
|---|---|
| Source | U.S. Pipeline and Hazardous Materials Safety Administration (PHMSA) |
| URL | <https://www.phmsa.dot.gov/data-and-statistics/pipeline/distribution-transmission-gathering-lng-and-liquid-accident-and-incident-data> |
| Legal status | U.S. federal government work — **public domain** (no proprietary operator records) |
| Included corpus | `data/phmsa_corpus/phmsa_test_set_matched.jsonl` (9,616 processed public records across Gas Distribution, Gas Transmission, and Hazardous Liquid) + `parse_phmsa.py` |
| Included benchmarks | `data/evaluation/RQ1_60cases/` (60 stratified incidents), `data/evaluation/RQ2_120runs/` (30 paired incidents × 4 factorial arms = 120 runs), `data/demo/` (6 demo cases), `R25_guard_router/`, `R26_safety_regression/` |

## Privacy & Security Verification

- Contact emails and U.S. telephone numbers appearing in raw public PHMSA narratives are redacted (`[REDACTED_EMAIL]`, `[REDACTED_PHONE]`) prior to distribution.
- No proprietary operator records or API credentials are stored anywhere in this repository (`"credential_value": "NOT STORED"`).
- See [`kb/LICENSE`](kb/LICENSE) for the CC BY 4.0 knowledge base license and [`SECURITY.md`](SECURITY.md) for operational safety boundaries.
- When redistributing PHMSA-derived files, please retain the official PHMSA source URL above.
