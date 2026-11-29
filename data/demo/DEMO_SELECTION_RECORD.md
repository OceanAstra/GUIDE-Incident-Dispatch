# Demo data selection record

## What this directory is

`demo_cases.jsonl` holds **6 real PHMSA incidents** drawn from the same 30-case R24
cohort that the reported RQ2 result used. They exist so a reviewer can load the KB,
run Guard → Verifier → Router and inspect the output structure **without any API key**.

`data/demo/` is a smoke test only. It is **not** a result denominator, and no number in
the paper is computed from it. Paper statistics are recomputed from
`data/evaluation/` and `results/frozen_outputs/`.

## Selection rule (declared before looking at any model output)

- **R1 — fault-type coverage (applies to all five types).** Walk the cohort
  alphabetically by `case_uid`; take the first case of the required `fault_type`
  whose `(dataset, severity)` pair is not already used. If every pair is taken,
  take the alphabetically first case of that type.
  Fault-type coverage is declared to outrank dataset variety.
- **R2 — severity-5 branch coverage.** Additionally include one severity-5 case for
  FAULT_LEAK and one for FAULT_HIT, alphabetically first among that type/severity.

No model output, Guard verdict or route was consulted when selecting.

## Outcome of applying the rule

| case_uid | type | severity | selected_by |
|---|---|---|---|
| PHMSA::gas_distribution::20100059 | FAULT_LEAK | 1 | R1_fault_type_coverage |
| PHMSA::gas_distribution::20120104 | FAULT_HIT | 3 | R1_fault_type_coverage |
| PHMSA::hazardous_liquid::20240003 | FAULT_GSPT | 3 | R1_fault_type_coverage |
| PHMSA::gas_distribution::20220033 | FAULT_RUPTURE | 3 | R1_fault_type_coverage |
| PHMSA::gas_transmission::20140148 | FAULT_EQUIP | 4 | R1_fault_type_coverage |
| PHMSA::gas_distribution::20160126 | FAULT_HIT | 5 | R2_severity5_branch_coverage |

## Disclosed gaps

- **No severity-5 FAULT_LEAK case is included.** The R24 cohort contains no
  severity-5 FAULT_LEAK at all (its FAULT_LEAK severities are 1, 3 and 4), so R2 could
  not be satisfied for that type without reaching outside the reported cohort. It was
  not substituted; the gap is recorded here instead.
  Consequence for the smoke test: the `severity == 5 AND FAULT_LEAK` HSO mandatory-roster
  branch (which forces `OCC_029` into the primary seat) is exercised only by the R25
  contract scenarios, not by the demo set.
- Two of six cases share `gas_distribution`; this is the consequence of letting
  fault-type coverage outrank dataset variety, as declared above.
