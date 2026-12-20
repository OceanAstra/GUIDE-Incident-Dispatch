#!/usr/bin/env python3
"""Assemble the T2 deliverables from the replay + matrix CSVs."""
from __future__ import annotations
import csv, json
from pathlib import Path

root = Path(__file__).resolve().parent.parent
D = root / "data"
a = {(r["dataset"], r["id"]): r for r in csv.DictReader(open(D / "paired_replay_frozen.csv"))}
b = {(r["dataset"], r["id"]): r for r in csv.DictReader(open(D / "paired_replay_r26.csv"))}
mx = {(r["dataset"], r["id"]): r for r in csv.DictReader(open(D / "t2_guard_verifier_matrix.csv"))}
pm = {(r["dataset"], r["id"]): r for r in csv.DictReader(open(D / "p5_common_metric.csv"))}

# paired_replay.csv — one row per candidate, both versions side by side
cols = ["dataset", "id", "case_uid",
        "pre_hard_n_frozen", "pre_hard_n_r26", "post_hard_n_frozen", "post_hard_n_r26",
        "P2_pre_frozen", "P2_pre_r26", "P4_pre_frozen", "P4_pre_r26", "P7_pre_frozen", "P7_pre_r26",
        "patches_frozen", "patches_r26", "route_frozen", "route_r26", "route_changed",
        "guard_errors_frozen", "guard_errors_r26",
        "post_guard_frozen_verify_frozen", "post_guard_frozen_verify_r26",
        "post_guard_r26_verify_frozen", "post_guard_r26_verify_r26",
        "p5_emergency_only_post_frozen", "p5_emergency_only_post_r26"]
with open(D / "paired_replay.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n"); w.writeheader()
    for k in sorted(a):
        ra, rb, m, p = a[k], b[k], mx[k], pm[k]
        w.writerow({
            "dataset": k[0], "id": k[1], "case_uid": ra["case_uid"],
            "pre_hard_n_frozen": ra["pre_hard_n"], "pre_hard_n_r26": rb["pre_hard_n"],
            "post_hard_n_frozen": ra["post_hard_n"], "post_hard_n_r26": rb["post_hard_n"],
            "P2_pre_frozen": ra["pre_p2"], "P2_pre_r26": rb["pre_p2"],
            "P4_pre_frozen": ra["pre_p4"], "P4_pre_r26": rb["pre_p4"],
            "P7_pre_frozen": ra["pre_p7"], "P7_pre_r26": rb["pre_p7"],
            "patches_frozen": ra["patches"], "patches_r26": rb["patches"],
            "route_frozen": ra["route"], "route_r26": rb["route"],
            "route_changed": int(ra["route"] != rb["route"]),
            "guard_errors_frozen": ra["guard_errors"], "guard_errors_r26": rb["guard_errors"],
            "post_guard_frozen_verify_frozen": m["post_frozen_guard_frozen_verify"],
            "post_guard_frozen_verify_r26": m["post_frozen_guard_r26_verify"],
            "post_guard_r26_verify_frozen": m["post_r26_guard_frozen_verify"],
            "post_guard_r26_verify_r26": m["post_r26_guard_r26_verify"],
            "p5_emergency_only_post_frozen": p["p5_strict_post_frozen"],
            "p5_emergency_only_post_r26": p["p5_strict_post_r26"],
        })

# version_matrix.csv — experiment/claim -> which version, denominator, reproduced?
rows = [
    ("RQ1 main benchmark", "frozen vNext", "60 real PHMSA candidates", "7->0 pre/post hard; p=0.0156",
     "reproduced by scripts/reproduce_tables.py", "YES", "base only; not re-run on R26 v2"),
    ("RQ1 unified-severity sensitivity", "frozen vNext", "same 60 candidates", "25->0; p=5.96e-08",
     "reproduced", "YES", "counterfactual replay, not a rerun"),
    ("RQ2 primary 3-arm ablation (M3)", "frozen vNext", "30 paired incidents", "46.7%->13.3%",
     "data/historical_audit/figure_tables/F2_cost_safety.csv", "REUSED (not recomputed here)", "historical M3 outputs not in packet"),
    ("RQ2 four-arm factorial (DeepSeek)", "frozen vNext", "30 incidents x 4 arms = 120 runs (99 parsed)",
     "ITT 5/4/8/5; Holm p=1.0", "reproduced", "YES", "21 unparsed runs kept in ITT denominator"),
    ("RQ3 missing-data / abstention", "frozen vNext", "60 + 30 paired", "60/60 REVIEW; 30/30->0/30",
     "reproduced via reproduce_tables.py", "YES", "synthetic telemetry flagged as such"),
    ("RQ3 latency", "frozen vNext", "1200 trials", "p50 944.7us / p95 1032.7us", "reproduced", "YES", "post-processing only"),
    ("R25 guard contract", "frozen vNext", "60 locked candidates", "25/25 repair, 0/30 unnecessary, 39/39 audit",
     "shipped CSVs + independent replay", "YES (replay)", "oracle = own rule text"),
    ("R26 v2 boundary fixtures", "R26 v2", "22 targeted fixtures", "22/22 as declared",
     "independent replay (r27_t2_checks.py)", "YES", "frozen passes 7/22 on the same fixtures"),
    ("R26 v2 219-row reuse parity", "R26 v2", "219 archived candidates", "219/219 identical",
     "independent replay", "YES", "single vs fresh GuardPipeline instance"),
    ("R26 v2 unsafe-ACCEPT gate", "R26 v2", "22 fixtures + 219 candidates = 241",
     "10 -> 0 unsafe ACCEPT", "independent gate re-implementation", "YES", "10 hits were all on the 22 fixtures"),
    ("Base vs R26 paired replay", "both", "219 archived candidates", "route drift 6/219 (all R25 P7)",
     "NEW (this R27)", "PARTIAL", "rule definitions differ; see version_summary.md"),
    ("P5 common-metric check", "both", "219 archived candidates", "POST P5: base 0, R26 11 under emergency-only",
     "NEW (this R27)", "NO - REGRESSION", "R26 admits INSPECTION/CONSTRUCTION/NDT crews at severity>=4"),
]
with open(D / "version_matrix.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["experiment", "version", "denominator", "reported_result", "evidence_path", "reproduced_in_r27", "note"])
    w.writerows(rows)
print(json.dumps({"paired_replay": len(a), "version_matrix": len(rows)}, ensure_ascii=False))
