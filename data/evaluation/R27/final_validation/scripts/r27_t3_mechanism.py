#!/usr/bin/env python3
"""R27 T3 — A/B/C post-processing isolation grid on archived candidates.

Reuses the SAME archived candidates as T2 (no new generation, no new KB):
  A  raw candidate                     (nothing applied)
  B  verification only                 (verify; candidate unchanged)
  C  Guard + verification              (GUIDE post-processing)

Scored offline with the SAME deterministic evaluator (frozen = base) for all three
conditions, so A and B must be identical by construction; that identity is the
control that shows the comparison is post-processing-only. Route is reported only
for C (A/B have no routed state) — per START_HERE T3 we do not fake B/C route
equivalence. All rows are archived model outputs; none is synthetic.
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, sys
from pathlib import Path

pkg = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(pkg / "scripts"))
spec = ilu.spec_from_file_location("b", pkg / "scripts" / "a2_bootstrap.py")
b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
m = b.load(b.FROZEN, b.KB)
CD, ES = m["CandidateDispatch"], m["ExecutionStatus"]
verify, Guard, route_fn = m["verify_deterministic"], m["GuardPipeline"], m["route_from_guarded"]

def load_rows():
    rows = []
    for p in sorted((pkg / "data/evaluation/RQ1_60cases").iterdir()):
        if p.is_dir():
            c = json.loads((p / "raw_candidate.json").read_text()); c = c.get("final_dispatch") or c
            rows.append(("RQ1_real", p.name, c,
                         json.loads((p / "source_input.json").read_text()), None))
    for line in (pkg / "data/evaluation/RQ2_120runs/all_120_runs.jsonl").read_text().splitlines():
        if not line.strip(): continue
        r = json.loads(line)
        if r.get("parse_status") == "success" and r.get("candidate"):
            rows.append(("R24_real", r["run_id"], r["candidate"], r["fault"], r.get("provenance")))
    for r in csv.DictReader(open(pkg / "data/evaluation/R25_guard_router/scenario_manifest.csv", encoding="utf-8-sig")):
        rows.append(("R25_locked", r["scenario_id"], json.loads(r["candidate_json"]),
                     {"type": r["fault_type"], "severity": int(r["severity"]), "mechanism": r["mechanism"]},
                     {"pressure_ratio": {"provenance": "MISSING_UNKNOWN"},
                      "has_ffs_trigger": {"provenance": "MISSING_UNKNOWN"}}))
    return rows

def mk(c):
    return CD(primary=c.get("primary", "") or "", support=tuple(c.get("support") or ()),
              crew=c.get("crew", "") or "", engineer=c.get("engineer", "") or "",
              escalation=c.get("escalation", "") or "", actions=tuple(c.get("actions") or ()),
              confidence=float(c.get("confidence", 0) or 0))

out = []
for ds, rid, c, fault, prov in load_rows():
    cand = mk(c)
    vA = verify(cand, fault, None, prov)                       # A: raw, scored
    vB = verify(cand, fault, None, prov)                       # B: verify only, unchanged
    g  = Guard().apply(cand, fault)
    vC = verify(g.candidate, fault, None, prov)                # C: guard + verify
    rC = route_fn(g, ES(converged=True, stop_reason="FINAL", fallback_reason="",
                        iteration_count=1, latency_ms=0.0), vC)
    out.append(dict(dataset=ds, id=rid,
        A_hard=int(bool(vA.hard_violations)), B_hard=int(bool(vB.hard_violations)),
        C_hard=int(bool(vC.hard_violations)),
        A_not_eval=int(any(d.get("verdict") == "NOT_EVALUABLE" for d in vA.details.values())),
        C_not_eval=int(any(d.get("verdict") == "NOT_EVALUABLE" for d in vC.details.values())),
        patches=len(g.patches), route_C=rC.route,
        A_rules="|".join(h.split(":")[0] for h in vA.hard_violations),
        C_rules="|".join(h.split(":")[0] for h in vC.hard_violations)))

d = Path(sys.argv[2]); d.parent.mkdir(parents=True, exist_ok=True)
with open(d, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n"); w.writeheader(); w.writerows(out)
print(json.dumps({"n": len(out), "identical_A_B": all(r["A_hard"] == r["B_hard"] for r in out)}, ensure_ascii=False))
