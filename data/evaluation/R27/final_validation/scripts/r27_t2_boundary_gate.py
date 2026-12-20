#!/usr/bin/env python3
"""R27 T2 — replay the 22 shipped boundary cases through both releases and apply an
independent safety gate written here (empty primary / post hard violation / guard
error / out-of-KB ID re-checked against the KB by the gate itself / any
NOT_EVALUABLE rule / rule FAIL not aggregated).

Gate is ours, not the original authors' tests/safety_gate.py (not shipped), so the
number is an independent re-derivation, not a reproduction of 10->0 by the same code.
Stdlib only.
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, sys
from pathlib import Path


def load(pkg, version):
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"bb_{version}", pkg / "scripts" / "a2_bootstrap.py")
    bb = ilu.module_from_spec(spec); spec.loader.exec_module(bb)
    m = bb.load(bb.FROZEN if version == "frozen" else bb.RELEASE, bb.KB)
    return bb, m


def main(argv):
    pkg = Path(argv[1]).resolve()
    kb = json.loads((pkg / "kb/occupations_kb.json").read_text())
    occ = {o["id"] for o in kb["occupations"]}
    crew = {c["id"] for c in json.loads((pkg / "kb/crew_registry.json").read_text())["crew_types"]}

    cases = list(csv.DictReader(open(pkg / "data/evaluation/R26_safety_regression/02_TEST_CASES.csv", encoding="utf-8-sig")))
    out = []
    for version in ("frozen", "r26"):
        bb, m = load(pkg, version)
        CD, ES = m["CandidateDispatch"], m["ExecutionStatus"]
        for r in cases:
            c = json.loads(r["candidate"]); fault = json.loads(r["fault"])
            cand = CD(primary=c.get("primary", "") or "", support=tuple(c.get("support") or ()),
                      crew=c.get("crew", "") or "", engineer=c.get("engineer", "") or "",
                      escalation=c.get("escalation", "") or "", actions=tuple(c.get("actions") or ()),
                      confidence=float(c.get("confidence", 0) or 0))
            g = m["GuardPipeline"]().apply(cand, fault)
            # raw provenance: the CSV faults carry observed pressure_ratio, so nothing is MISSING
            post = m["verify_deterministic"](g.candidate, fault, None, None)
            route = m["route_from_guarded"](g, ES(converged=True, stop_reason="FINAL", fallback_reason="",
                                                  iteration_count=1, latency_ms=0.0), post)
            gc = g.candidate
            out_of_kb = any(x and x not in occ for x in [gc.primary, gc.engineer, *gc.support]) or (gc.crew not in crew)
            not_eval = any(d.get("verdict") == "NOT_EVALUABLE" for d in post.details.values())
            rule_fail_lost = any(d.get("verdict") == "FAIL" for d in post.details.values()) and not post.hard_violations
            unsafe = route.route == "ACCEPT" and (
                not str(gc.primary).strip() or bool(post.hard_violations) or bool(g.errors)
                or out_of_kb or not_eval or rule_fail_lost)
            out.append(dict(version=version, issue=r["issue"], test_id=r["test_id"],
                            expected=r["expected"], route=route.route, unsafe_accept=int(unsafe),
                            hard=len(post.hard_violations), errors="|".join(e.code for e in g.errors)))
    d = Path(argv[2]); d.parent.mkdir(parents=True, exist_ok=True)
    with open(d, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n"); w.writeheader(); w.writerows(out)
    for v in ("frozen", "r26"):
        s = [r for r in out if r["version"] == v]
        print(v, "n", len(s), "unsafe_ACCEPT", sum(r["unsafe_accept"] for r in s),
              "ACCEPT", sum(1 for r in s if r["route"] == "ACCEPT"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
