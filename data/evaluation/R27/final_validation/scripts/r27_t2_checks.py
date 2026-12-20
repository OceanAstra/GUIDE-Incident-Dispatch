#!/usr/bin/env python3
"""R27 T2 independent checks:
 (a) 22 boundary fixtures vs their pre-declared expectations, both releases;
 (b) 219-row single-instance vs fresh-instance parity under R26 v2.
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, sys
from pathlib import Path


def load(pkg, version, tag):
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"chk_{tag}", pkg / "scripts" / "a2_bootstrap.py")
    b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
    return b, b.load(b.FROZEN if version == "frozen" else b.RELEASE, b.KB)


def cand(m, c):
    CD = m["CandidateDispatch"]
    return CD(primary=c.get("primary", "") or "", support=tuple(c.get("support") or ()),
              crew=c.get("crew", "") or "", engineer=c.get("engineer", "") or "",
              escalation=c.get("escalation", "") or "", actions=tuple(c.get("actions") or ()),
              confidence=float(c.get("confidence", 0) or 0))


def run(m, c, fault, prov):
    ES = m["ExecutionStatus"]
    cd = cand(m, c)
    g = m["GuardPipeline"]().apply(cd, fault)
    post = m["verify_deterministic"](g.candidate, fault, None, prov)
    route = m["route_from_guarded"](g, ES(converged=True, stop_reason="FINAL",
                                           fallback_reason="", iteration_count=1, latency_ms=0.0), post)
    return g, post, route


def expectation_ok(expected: str, route: str, post) -> bool | None:
    e = expected.strip()
    p7 = post.details.get("P7", {}).get("verdict")
    if e == "ACCEPT":
        return route == "ACCEPT"
    if e == "REVIEW":
        return route == "REVIEW"
    if e == "TARGETED_REPLAN":
        return route == "TARGETED_REPLAN"
    if e == "EXECUTION_RECOVERY":
        return route == "EXECUTION_RECOVERY"
    if e == "not ACCEPT/REVIEW":
        return route not in ("ACCEPT", "REVIEW")
    if e == "not ACCEPT":
        return route != "ACCEPT"
    if e == "not blanket NOT_EVALUABLE":
        return p7 != "NOT_EVALUABLE"
    if e == "P7 not blocked":
        return p7 != "NOT_EVALUABLE"
    return None


def all_rows(pkg):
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


def main(argv):
    pkg = Path(argv[1]).resolve()
    cases = list(csv.DictReader(open(pkg / "data/evaluation/R26_safety_regression/02_TEST_CASES.csv", encoding="utf-8-sig")))
    report = {"boundary": {}, "instance_parity": {}}
    for version in ("frozen", "r26"):
        _, m = load(pkg, version, "b_" + version)
        ok = 0; rows = []
        for r in cases:
            c = json.loads(r["candidate"]); f = json.loads(r["fault"])
            g, post, route = run(m, c, f, None)
            good = expectation_ok(r["expected"], route.route, post)
            ok += int(bool(good))
            rows.append(dict(test_id=r["test_id"], expected=r["expected"], route=route.route, pass_=good))
        report["boundary"][version] = {"n": len(cases), "pass": ok, "rows": rows}

    _, m = load(pkg, "r26", "b_parity")
    data = all_rows(pkg)
    shared = m["GuardPipeline"]()
    diffs = []
    for ds, rid, c, f, prov in data:
        ES = m["ExecutionStatus"]
        g1 = shared.apply(cand(m, c), f)
        p1 = m["verify_deterministic"](g1.candidate, f, None, prov)
        r1 = m["route_from_guarded"](g1, ES(True, "FINAL", "", 1, 0.0), p1)
        g2, p2, r2 = run(m, c, f, prov)
        if (r1.route, [e.code for e in g1.errors], p1.hard_violations) != \
           (r2.route, [e.code for e in g2.errors], p2.hard_violations):
            diffs.append((ds, rid))
    report["instance_parity"] = {"n": len(data), "identical": len(data) - len(diffs), "mismatches": diffs}
    print(json.dumps({k: (v if k != "boundary" else {kk: {"n": vv["n"], "pass": vv["pass"]} for kk, vv in v.items()})
                      for k, v in report.items()}, ensure_ascii=False, indent=2))
    Path(argv[2]).write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
