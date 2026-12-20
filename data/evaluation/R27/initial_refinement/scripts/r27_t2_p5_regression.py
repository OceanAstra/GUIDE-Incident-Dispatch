#!/usr/bin/env python3
"""R27 T2 — minimal demonstration of the P5 semantics regression in R26 v2.

Synthetic, clearly labelled. Severity-4 leak with COMPLETE process evidence, so P1/P7
are evaluable and the route is decided by the crew rule alone.

  frozen : HSO rewrites a legal-but-non-emergency crew -> CREW_EMERGENCY; P5 FAIL pre, PASS post.
  R26v2  : HSO keeps CREW_INSPECTION (it is one of the 4 registry IDs); P5 PASS; route ACCEPT.

This is the failure mode T2's acceptance criteria call "covered rule must not regress".
No model call; nothing is written outside the R27 output tree.
"""
from __future__ import annotations
import importlib.util as ilu, json, sys
from pathlib import Path


def boot(pkg, version, tag):
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"p5r_{tag}", pkg / "scripts" / "a2_bootstrap.py")
    b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
    return b.load(b.FROZEN if version == "frozen" else b.RELEASE, b.KB)


def main(argv):
    pkg = Path(argv[1]).resolve()
    fault = {"type": "FAULT_LEAK", "severity": 4, "mechanism": "腐蚀",
             "pressure_ratio": 0.40, "has_ffs_trigger": False}
    prov = {"pressure_ratio": {"provenance": "SYNTHETIC_TEST_CONTEXT"},
            "has_ffs_trigger": {"provenance": "SYNTHETIC_TEST_CONTEXT"}}
    cand = {"primary": "OCC_033", "support": ["OCC_030"], "crew": "CREW_INSPECTION",
            "engineer": "", "escalation": "REQUIRED", "actions": [], "confidence": 0.80}
    out = {"synthetic": True, "note": "SYNTHETIC probe — not a field record",
           "fault": fault, "candidate_in": cand, "results": {}}
    for version in ("frozen", "r26"):
        m = boot(pkg, version, version)
        CD, ES = m["CandidateDispatch"], m["ExecutionStatus"]
        c = CD(primary=cand["primary"], support=tuple(cand["support"]), crew=cand["crew"],
               engineer=cand["engineer"], escalation=cand["escalation"],
               actions=tuple(cand["actions"]), confidence=cand["confidence"])
        pre = m["verify_deterministic"](c, fault, None, prov)
        g = m["GuardPipeline"]().apply(c, fault)
        post = m["verify_deterministic"](g.candidate, fault, None, prov)
        route = m["route_from_guarded"](g, ES(converged=True, stop_reason="FINAL",
                                              fallback_reason="", iteration_count=1,
                                              latency_ms=0.0), post)
        out["results"][version] = {
            "P5_pre": pre.details["P5"]["verdict"],
            "P5_post": post.details["P5"]["verdict"],
            "crew_after_guard": g.candidate.crew,
            "route": route.route,
            "route_reason": route.reason,
            "post_rules": {k: v.get("verdict") for k, v in post.details.items()},
        }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    Path(argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
