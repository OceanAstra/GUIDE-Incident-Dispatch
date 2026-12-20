#!/usr/bin/env python3
"""R27-Final T1: idempotency probe + R26-vs-R27 side-effect field diff.

For each of the 219 archived rows, run Guard twice where the second call's input is
the first call's output (fault/provenance unchanged). Records:
  - business-field diffs between pass 1 and pass 2
  - verdict / patch / error / route changes
  - whether the raw (pre-guard) invalid-ID evidence survives
Also diffs the emitted business fields between stock R26 and R27 for the same input.

Stdlib only. No model, no network.

Usage: python3 -I r27v2_idempotency.py <r27_pkg> <r26_pkg> <ignored> <out_dir>
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, sys
from pathlib import Path

FIELDS = ("primary", "support", "crew", "engineer", "escalation", "actions", "confidence")


def boot(pkg, tag):
    pkg = Path(pkg).resolve()
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"idem_{tag}", pkg / "scripts" / "a2_bootstrap.py")
    b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
    return b, b.load(b.RELEASE, b.KB)


def rows(pkg):
    pkg = Path(pkg)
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


def mk(m, c):
    CD = m["CandidateDispatch"]
    return CD(primary=c.get("primary", "") or "", support=tuple(c.get("support") or ()),
              crew=c.get("crew", "") or "", engineer=c.get("engineer", "") or "",
              escalation=c.get("escalation", "") or "", actions=tuple(c.get("actions") or ()),
              confidence=float(c.get("confidence", 0) or 0))


def as_dict(c):
    return {"primary": c.primary, "support": list(c.support), "crew": c.crew,
            "engineer": c.engineer, "escalation": c.escalation,
            "actions": list(c.actions), "confidence": c.confidence}


def run(m, cand, fault, prov):
    ES = m["ExecutionStatus"]
    g = m["GuardPipeline"]().apply(cand, fault)
    post = m["verify_deterministic"](g.candidate, fault, None, prov)
    r = m["route_from_guarded"](g, ES(True, "FINAL", "", 1, 0.0), post)
    return g, post, r


def main(argv):
    r27_pkg, r26_pkg, _, outdir = argv[1], argv[2], argv[3], argv[4]
    _, m27 = boot(r27_pkg, "r27")
    _, m26 = boot(r26_pkg, "r26")
    data = rows(Path(r27_pkg))
    idem, side = [], []
    for ds, rid, c, fault, prov in data:
        g1, p1, r1 = run(m27, mk(m27, c), fault, prov)
        # second pass: input = first output
        g2, p2, r2 = run(m27, g1.candidate, fault, prov)
        f1, f2 = as_dict(g1.candidate), as_dict(g2.candidate)
        diffs = [k for k in FIELDS if f1[k] != f2[k]]
        v1 = {k: v.get("verdict") for k, v in p1.details.items()}
        v2 = {k: v.get("verdict") for k, v in p2.details.items()}
        idem.append(dict(dataset=ds, id=rid,
                         field_diffs="|".join(diffs),
                         pass2_patch_events=len(g2.patches),
                         pass2_patch_rules="|".join(p.rule_id for p in g2.patches),
                         verdict_change=int(v1 != v2),
                         hard1=len(p1.hard_violations), hard2=len(p2.hard_violations),
                         errors1="|".join(e.code for e in g1.errors),
                         errors2="|".join(e.code for e in g2.errors),
                         route1=r1.route, route2=r2.route, route_change=int(r1.route != r2.route),
                         raw_invalid_crew=c.get("crew", "") if c.get("crew") and c.get("crew") not in
                         {"CREW_EMERGENCY", "CREW_INSPECTION", "CREW_CONSTRUCTION", "CREW_NDT"} else ""))
        # side effect: stock R26 vs R27 on the SAME input
        gs, ps, rs = run(m26, mk(m26, c), fault, prov)
        fs = as_dict(gs.candidate)
        sd = [k for k in FIELDS if fs[k] != f1[k]]
        if sd or rs.route != r1.route or len(ps.hard_violations) != len(p1.hard_violations) or \
           [e.code for e in gs.errors] != [e.code for e in g1.errors]:
            side.append(dict(dataset=ds, id=rid, field_diffs="|".join(sd),
                             r26_crew=fs["crew"], r27_crew=f1["crew"],
                             r26_route=rs.route, r27_route=r1.route,
                             r26_hard=len(ps.hard_violations), r27_hard=len(p1.hard_violations),
                             r26_errors="|".join(e.code for e in gs.errors),
                             r27_errors="|".join(e.code for e in g1.errors)))
    for name, rs in (("idempotency_diff.csv", idem), ("sideeffect_diff.csv", side)):
        with open(Path(outdir) / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rs[0]), lineterminator="\n"); w.writeheader(); w.writerows(rs)
    print(json.dumps({
        "n": len(idem),
        "idempotent_rows": sum(1 for r in idem if not r["field_diffs"] and r["pass2_patch_events"] == 0
                               and not r["route_change"] and not r["verdict_change"]),
        "rows_with_field_diff": sum(1 for r in idem if r["field_diffs"]),
        "rows_with_pass2_patch": sum(1 for r in idem if r["pass2_patch_events"] > 0),
        "rows_with_route_change": sum(1 for r in idem if r["route_change"]),
        "rows_with_verdict_change": sum(1 for r in idem if r["verdict_change"]),
        "raw_invalid_crew_rows": sum(1 for r in idem if r["raw_invalid_crew"]),
        "side_effect_rows": len(side),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
