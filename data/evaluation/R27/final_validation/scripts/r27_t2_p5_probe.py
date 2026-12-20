#!/usr/bin/env python3
"""R27 T2 probe — P5 semantics under COMPLETE evidence (synthetic, clearly labelled).

The archived real traces have pressure_ratio MISSING, so they route to REVIEW for
other reasons and never reach ACCEPT. This probe supplies complete process evidence
(so P1/P7 are evaluable) and changes only the crew to a legal-but-non-emergency tier,
to show what P5 does to the route in each release.

  synthetic: candidate crew=CREW_INSPECTION, severity=4, valid primary, pressure known.

NOT a field record; no model call.
"""
from __future__ import annotations
import importlib.util as ilu, json, sys
from pathlib import Path


def boot(pkg, version):
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"p5_{version}", pkg / "scripts" / "a2_bootstrap.py")
    b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
    m = b.load(b.FROZEN if version == "frozen" else b.RELEASE, b.KB)
    return m


def main(argv):
    pkg = Path(argv[1]).resolve()
    fault = {"type": "FAULT_LEAK", "severity": 4, "mechanism": "腐蚀",
             "pressure_ratio": 0.4, "has_ffs_trigger": False}
    prov = {"pressure_ratio": {"provenance": "SYNTHETIC_TEST_CONTEXT"},
            "has_ffs_trigger": {"provenance": "SYNTHETIC_TEST_CONTEXT"}}
    base = {"primary": "OCC_033", "support": ["OCC_030", "OCC_037"],
            "engineer": "", "escalation": "REQUIRED", "actions": [], "confidence": 0.8}
    out = {"synthetic": True, "fault": fault, "provenance": "SYNTHETIC_TEST_CONTEXT", "cases": []}
    for crew in ("CREW_EMERGENCY", "CREW_INSPECTION", "CREW_CONSTRUCTION", "CREW_NDT",
                 "CREW_EMERGENCY_01"):
        row = {"crew_in": crew}
        for version in ("frozen", "r26"):
            m = boot(pkg, version)
            CD, ES = m["CandidateDispatch"], m["ExecutionStatus"]
            c = CD(primary=base["primary"], support=tuple(base["support"]), crew=crew,
                   engineer=base["engineer"], escalation=base["escalation"],
                   actions=(), confidence=base["confidence"])
            g = m["GuardPipeline"]().apply(c, fault)
            post = m["verify_deterministic"](g.candidate, fault, None, prov)
            route = m["route_from_guarded"](g, ES(converged=True, stop_reason="FINAL",
                                                  fallback_reason="", iteration_count=1,
                                                  latency_ms=0.0), post)
            row[version] = {"crew_after_guard": g.candidate.crew,
                            "P5": post.details["P5"]["verdict"],
                            "hard": list(post.hard_violations), "route": route.route}
        out["cases"].append(row)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
