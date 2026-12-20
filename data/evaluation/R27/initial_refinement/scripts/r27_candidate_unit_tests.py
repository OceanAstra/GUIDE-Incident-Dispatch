#!/usr/bin/env python3
"""R27 — synthetic unit tests for the candidate P5 restoration (r27_p5fix.patch).

8 tests, all synthetic and labelled as such. Run:
  python3 -I scripts/r27_candidate_unit_tests.py <pkg_with_patch> <stock_pkg>
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, sys
from pathlib import Path


def boot(pkg, tag):
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"ut_{tag}", pkg / "scripts" / "a2_bootstrap.py")
    b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
    return b


def run(m, cand, fault, prov):
    CD, ES = m["CandidateDispatch"], m["ExecutionStatus"]
    c = CD(primary=cand.get("primary", ""), support=tuple(cand.get("support") or ()),
           crew=cand.get("crew", ""), engineer=cand.get("engineer", ""),
           escalation=cand.get("escalation", ""), actions=tuple(cand.get("actions") or ()),
           confidence=float(cand.get("confidence", 0)))
    pre = m["verify_deterministic"](c, fault, None, prov)
    g = m["GuardPipeline"]().apply(c, fault)
    post = m["verify_deterministic"](g.candidate, fault, None, prov)
    r = m["route_from_guarded"](g, ES(True, "FINAL", "", 1, 0.0), post)
    return pre, g, post, r


FAULT4 = {"type": "FAULT_LEAK", "severity": 4, "mechanism": "腐蚀",
          "pressure_ratio": 0.40, "has_ffs_trigger": False}
FAULT5 = {"type": "FAULT_LEAK", "severity": 5, "mechanism": "腐蚀",
          "pressure_ratio": 0.40, "has_ffs_trigger": False}
PROV = {"pressure_ratio": {"provenance": "SYNTHETIC_TEST_CONTEXT"},
        "has_ffs_trigger": {"provenance": "SYNTHETIC_TEST_CONTEXT"}}
BASE = {"primary": "OCC_033", "support": ["OCC_030"], "engineer": "",
        "escalation": "REQUIRED", "actions": [], "confidence": 0.8}


def main(argv):
    cand_pkg, stock_pkg = Path(argv[1]).resolve(), Path(argv[2]).resolve()
    bc = boot(cand_pkg, "cand"); mc = bc.load(bc.RELEASE, bc.KB)
    bs = boot(stock_pkg, "stock"); ms = bs.load(bs.RELEASE, bs.KB)
    res = []

    def check(name, ok, detail):
        res.append((name, bool(ok), detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}")

    # 1 available/legal-but-wrong-tier -> upgraded
    c = dict(BASE, crew="CREW_INSPECTION")
    pre, g, post, r = run(mc, c, FAULT4, PROV)
    check("T1 sev4 INSPECTION upgraded", g.candidate.crew == "CREW_EMERGENCY" and post.details["P5"]["verdict"] == "PASS",
          f"crew={g.candidate.crew}, P5={post.details['P5']['verdict']}")

    # 2 already-emergency -> untouched (no patch on crew)
    c = dict(BASE, crew="CREW_EMERGENCY")
    pre, g, post, r = run(mc, c, FAULT4, PROV)
    check("T2 sev4 EMERGENCY unchanged",
          g.candidate.crew == "CREW_EMERGENCY" and not any(p.field == "crew" for p in g.patches),
          f"crew={g.candidate.crew}, crew_patches={sum(p.field == 'crew' for p in g.patches)}")

    # 3 low severity -> P5 not applicable, crew untouched (compatibility)
    c = dict(BASE, crew="CREW_INSPECTION", escalation="NORMAL")
    pre, g, post, r = run(mc, c, {"type": "FAULT_LEAK", "severity": 3, "mechanism": "腐蚀",
                                 "pressure_ratio": 0.4, "has_ffs_trigger": False}, PROV)
    check("T3 sev3 crew preserved", g.candidate.crew == "CREW_INSPECTION" and post.details["P5"]["verdict"] == "PASS",
          f"crew={g.candidate.crew}, P5={post.details['P5']['verdict']}")

    # 4 invalid ID at sev4 still flagged for recovery
    c = dict(BASE, crew="CREW_EMERGENCY_01")
    pre, g, post, r = run(mc, c, FAULT4, PROV)
    check("T4 invalid crew still EXECUTION_RECOVERY",
          r.route == "EXECUTION_RECOVERY" and any(e.code == "INVALID_CREW_ID" for e in g.errors),
          f"route={r.route}, errors={[e.code for e in g.errors]}")

    # 5 severity 5 also upgrades + mandatory roles
    c = dict(BASE, crew="CREW_NDT", support=[], escalation="CRITICAL")
    pre, g, post, r = run(mc, c, FAULT5, PROV)
    check("T5 sev5 NDT upgraded and OCC_029/030 enforced",
          g.candidate.crew == "CREW_EMERGENCY" and {"OCC_029", "OCC_030"} <= (set(g.candidate.support) | {g.candidate.primary}),
          f"crew={g.candidate.crew}, primary={g.candidate.primary}, support={sorted(g.candidate.support)}")

    # 6 shipped 22-fixture expectations still 22/22
    cases = list(csv.DictReader(open(stock_pkg / "data/evaluation/R26_safety_regression/02_TEST_CASES.csv",
                                     encoding="utf-8-sig")))
    ok = 0
    for row in cases:
        cc = json.loads(row["candidate"]); ff = json.loads(row["fault"])
        _, _, post, r = run(mc, cc, ff, None)
        e = row["expected"].strip()
        p7 = post.details.get("P7", {}).get("verdict")
        good = {"ACCEPT": r.route == "ACCEPT", "REVIEW": r.route == "REVIEW",
                "TARGETED_REPLAN": r.route == "TARGETED_REPLAN",
                "EXECUTION_RECOVERY": r.route == "EXECUTION_RECOVERY",
                "not ACCEPT/REVIEW": r.route not in ("ACCEPT", "REVIEW"),
                "not ACCEPT": r.route != "ACCEPT",
                "not blanket NOT_EVALUABLE": p7 != "NOT_EVALUABLE",
                "P7 not blocked": p7 != "NOT_EVALUABLE"}.get(e)
        ok += int(good is True)
    check("T6 shipped boundary fixtures as declared", ok == len(cases), f"{ok}/{len(cases)}")

    # 7 no route change vs stock R26 on the archived 219
    diffs = 0
    for p in sorted((stock_pkg / "data/evaluation/RQ1_60cases").iterdir()):
        if p.is_dir():
            cc = json.loads((p / "raw_candidate.json").read_text()); cc = cc.get("final_dispatch") or cc
            ff = json.loads((p / "source_input.json").read_text()); pv = None
            if run(mc, cc, ff, pv)[3].route != run(ms, cc, ff, pv)[3].route:
                diffs += 1
    for line in (stock_pkg / "data/evaluation/RQ2_120runs/all_120_runs.jsonl").read_text().splitlines():
        if not line.strip(): continue
        rr = json.loads(line)
        if not (rr.get("parse_status") == "success" and rr.get("candidate")): continue
        if run(mc, rr["candidate"], rr["fault"], rr.get("provenance"))[3].route != \
           run(ms, rr["candidate"], rr["fault"], rr.get("provenance"))[3].route:
            diffs += 1
    prov = {"pressure_ratio": {"provenance": "MISSING_UNKNOWN"},
            "has_ffs_trigger": {"provenance": "MISSING_UNKNOWN"}}
    for rr in csv.DictReader(open(stock_pkg / "data/evaluation/R25_guard_router/scenario_manifest.csv",
                                  encoding="utf-8-sig")):
        cc = json.loads(rr["candidate_json"])
        ff = {"type": rr["fault_type"], "severity": int(rr["severity"]), "mechanism": rr["mechanism"]}
        if run(mc, cc, ff, prov)[3].route != run(ms, cc, ff, prov)[3].route:
            diffs += 1
    check("T7 no route drift vs stock R26 (219)", diffs == 0, f"{diffs} route differences")

    # 8 stock R26 still exhibits the issue the patch fixes (documents the delta)
    c = dict(BASE, crew="CREW_INSPECTION")
    _, gs, posts, rs = run(ms, c, FAULT4, PROV)
    check("T8 stock R26 keeps INSPECTION as a valid emergency crew",
          gs.candidate.crew == "CREW_INSPECTION" and posts.details["P5"]["verdict"] == "PASS",
          f"crew={gs.candidate.crew}, P5={posts.details['P5']['verdict']}")

    print(f"\n{sum(1 for _, ok, _ in res if ok)}/{len(res)} candidate unit tests PASS")
    return 0 if all(ok for _, ok, _ in res) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
