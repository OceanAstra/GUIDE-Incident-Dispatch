#!/usr/bin/env python3
"""R27 T2 addendum — common-evaluation-standard P5 comparison.

The two releases do not share one P5 predicate:
  base  : severity>=4 -> crew must start with "CREW_EMERGENCY"
  R26v2 : severity>=4 -> crew must be one of the 4 registry IDs (incl. INSPECTION/...)
So a raw PRE/POST count difference is partly a RULE-DEFINITION change, not a repair
difference. Here we score BOTH releases' guarded candidates with BOTH predicates,
on the same 219 archived rows. Stdlib only, no model.
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, sys
from pathlib import Path

pkg = Path(sys.argv[1]).resolve(); sys.path.insert(0, str(pkg / "scripts"))
spec = ilu.spec_from_file_location("b", pkg / "scripts" / "a2_bootstrap.py")
b = ilu.module_from_spec(spec); spec.loader.exec_module(b)

def load(version):
    m = b.load(b.FROZEN if version == "frozen" else b.RELEASE, b.KB)
    return m

def rows():
    out = []
    for p in sorted((pkg / "data/evaluation/RQ1_60cases").iterdir()):
        if p.is_dir():
            c = json.loads((p / "raw_candidate.json").read_text()); c = c.get("final_dispatch") or c
            out.append(("RQ1_real", p.name, c, json.loads((p / "source_input.json").read_text()), None))
    for line in (pkg / "data/evaluation/RQ2_120runs/all_120_runs.jsonl").read_text().splitlines():
        if not line.strip(): continue
        r = json.loads(line)
        if r.get("parse_status") == "success" and r.get("candidate"):
            out.append(("R24_real", r["run_id"], r["candidate"], r["fault"], r.get("provenance")))
    for r in csv.DictReader(open(pkg / "data/evaluation/R25_guard_router/scenario_manifest.csv", encoding="utf-8-sig")):
        out.append(("R25_locked", r["scenario_id"], json.loads(r["candidate_json"]),
                    {"type": r["fault_type"], "severity": int(r["severity"]), "mechanism": r["mechanism"]},
                    {"pressure_ratio": {"provenance": "MISSING_UNKNOWN"},
                     "has_ffs_trigger": {"provenance": "MISSING_UNKNOWN"}}))
    return out

def p5_base(c, fault):
    if fault.get("severity", 0) >= 4 and not str(c.get("crew", "")).startswith("CREW_EMERGENCY"):
        return 1
    return 0

def p5_strict(c, fault):
    """Registry membership but emergency-only semantics (the predicate the paper names)."""
    if fault.get("severity", 0) >= 4 and c.get("crew") != "CREW_EMERGENCY":
        return 1
    return 0

res = {}
for version in ("frozen", "r26"):
    m = load(version); CD = m["CandidateDispatch"]; G = m["GuardPipeline"]
    acc = []
    for ds, rid, c, fault, prov in rows():
        cand = CD(primary=c.get("primary", "") or "", support=tuple(c.get("support") or ()),
                  crew=c.get("crew", "") or "", engineer=c.get("engineer", "") or "",
                  escalation=c.get("escalation", "") or "", actions=tuple(c.get("actions") or ()),
                  confidence=float(c.get("confidence", 0) or 0))
        g = G().apply(cand, fault)
        post = {"crew": g.candidate.crew}
        acc.append(dict(dataset=ds, id=rid,
                        base_pre=p5_base(c, fault), strict_pre=p5_strict(c, fault),
                        base_post=p5_base(post, fault), strict_post=p5_strict(post, fault)))
    res[version] = acc

out = []
for i in range(len(res["frozen"])):
    a, b2 = res["frozen"][i], res["r26"][i]
    assert (a["dataset"], a["id"]) == (b2["dataset"], b2["id"])
    out.append(dict(dataset=a["dataset"], id=a["id"],
                    p5_base_pre_frozen=a["base_pre"], p5_base_pre_r26=b2["base_pre"],
                    p5_strict_pre_frozen=a["strict_pre"], p5_strict_pre_r26=b2["strict_pre"],
                    p5_base_post_frozen=a["base_post"], p5_base_post_r26=b2["base_post"],
                    p5_strict_post_frozen=a["strict_post"], p5_strict_post_r26=b2["strict_post"]))
d = Path(sys.argv[2]); d.parent.mkdir(parents=True, exist_ok=True)
with open(d, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n"); w.writeheader(); w.writerows(out)
print(json.dumps({"n": len(out)}, ensure_ascii=False))
