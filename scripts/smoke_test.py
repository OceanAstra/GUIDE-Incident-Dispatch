#!/usr/bin/env python3
"""Path B — smoke test. Runs the Guard/Verifier/Router chain on the shipped demo
set. No model, no network, no API key.

Two passes over the same 6 real cases:

  pass 1  "as-reported"   — only the fields the PHMSA record actually provides.
                           Every safety-relevant process field is MISSING_UNKNOWN, so
                           P1/P7 return NOT_EVALUABLE and every case routes to REVIEW.
                           This is the honest description of a real PHMSA record.

  pass 2  "context-added" — the same cases with pressure_ratio / has_ffs_trigger
                           SUPPlied by the tester, plus two deliberately broken
                           dispatches. This exists only to show that the state machine
                           reaches its other branches; the added values are not part
                           of the accident record and are labelled as synthetic.

This proves the code loads, the KB resolves, the chain executes and the output
structure is what the paper describes. It does NOT reproduce the paper's numbers —
those come from Path A (`reproduce_tables.py`) over the full frozen outputs.

The demo dispatches are rule-derived constructions, not model predictions; they are
labelled as such and are not scored.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))

import a2_bootstrap as boot  # noqa: E402

DEMO = PKG / "data" / "demo"
MISSING = {k: {"provenance": "MISSING_UNKNOWN"}
           for k in ("pressure_ratio", "has_ffs_trigger", "pipe_age", "cp_status", "coated_status")}
SYNTH = {"pressure_ratio": {"provenance": "SYNTHETIC_TEST_CONTEXT"},
         "has_ffs_trigger": {"provenance": "SYNTHETIC_TEST_CONTEXT"},
         "pipe_age": {"provenance": "MISSING_UNKNOWN"},
         "cp_status": {"provenance": "MISSING_UNKNOWN"},
         "coated_status": {"provenance": "MISSING_UNKNOWN"}}


def run(m, uid, dispatch, fault, prov):
    trace = boot.run_chain(m, dispatch, fault, prov)
    guarded = trace["guard"].candidate
    return {
        "case_uid": uid,
        "fault_type": fault["type"],
        "severity": fault["severity"],
        "input_dispatch": dispatch,
        "guarded_dispatch": {"primary": guarded.primary, "support": list(guarded.support),
                             "crew": guarded.crew, "escalation": guarded.escalation},
        "patches": [{"rule_id": p.rule_id, "field": p.field,
                     "old": p.old_value, "new": p.new_value} for p in trace["guard"].patches],
        "guard_errors": [e.code for e in trace["guard"].errors],
        "pre_hard_violations": list(trace["pre"].hard_violations),
        "post_hard_violations": list(trace["post"].hard_violations),
        "review_flags": list(trace["post"].review_flags),
        "route": trace["route"].route,
    }


def main() -> int:
    print("Agent2 smoke test — offline, no model, no API key\n")

    v = boot.verify_algorithm_is_unmodified()
    print(f"frozen algorithm unmodified: {v.get('ok')} ({v.get('n_files')} files)")
    if not v.get("ok"):
        print("REFUSING to run: shipped algorithm bytes do not match the manifest")
        return 2

    cases = [json.loads(l) for l in
             (DEMO / "demo_cases.jsonl").read_text(encoding="utf8").splitlines() if l.strip()]
    dispatches = {d["case_uid"]: d for d in
                  json.loads((DEMO / "demo_dispatches.json").read_text(encoding="utf8"))}
    m = boot.load()
    print(f"KB loaded from package: {(PKG / 'kb' / 'occupations_kb.json').is_file()} ({m['kb_dir']})")
    print(f"demo cases: {len(cases)}\n")

    pass1 = []
    print("pass 1 — as reported by PHMSA (all process fields MISSING_UNKNOWN)")
    for c in cases:
        uid, d = c["case_uid"], dispatches[c["case_uid"]]
        fault = {"type": c["type"], "severity": c["severity"], "mechanism": c["mechanism"],
                 "pressure_ratio": None, "has_ffs_trigger": None}
        r = run(m, uid, d["dispatch"], fault, MISSING)
        pass1.append(r)
        print(f"  {uid:<38} {c['type']:<14} sev{c['severity']}  patches={len(r['patches'])} "
              f"hard {len(r['pre_hard_violations'])}→{len(r['post_hard_violations'])}  route={r['route']}")

    pass2 = []
    print("\npass 2 — same cases, tester-supplied process context + 2 broken dispatches")
    for c in cases:
        uid, d = c["case_uid"], dispatches[c["case_uid"]]
        fault = {"type": c["type"], "severity": c["severity"], "mechanism": c["mechanism"],
                 "pressure_ratio": 0.30, "has_ffs_trigger": False}
        r = run(m, uid, d["dispatch"], fault, SYNTH)
        r["context_origin"] = "SYNTHETIC_TEST_CONTEXT (not in the PHMSA record)"
        pass2.append(r)
        print(f"  {uid:<38} {d['dispatch']['primary']:<8} patches={len(r['patches'])} "
              f"hard {len(r['pre_hard_violations'])}→{len(r['post_hard_violations'])}  route={r['route']}")

    c0 = cases[4]                                     # sev4 FAULT_EQUIP, valid legal dispatch
    d0 = dict(dispatches[c0["case_uid"]]["dispatch"])
    fault0 = {"type": c0["type"], "severity": c0["severity"], "mechanism": c0["mechanism"],
              "pressure_ratio": 0.30, "has_ffs_trigger": False}

    # The two broken dispatches are run on BOTH builds on purpose. The frozen version
    # produced the published RQ results, but it never wired the ontology-integrity
    # validator, so an invalid crew ID passes silently there. R26 v2 (shipped separately
    # in src/R26_v2_release) detects it. Showing both is the honest comparison.
    m_release = boot.load(PKG / "src" / "R26_v2_release")
    print("\npass 3 — same two broken dispatches on frozen vs R26 v2 release")
    for label, broken in (("broken crew ID (CREW_EMERGENCY_01)", {**d0, "crew": "CREW_EMERGENCY_01"}),
                          ("malformed escalation (HIGH_PRIORITY)", {**d0, "escalation": "HIGH_PRIORITY"})):
        rf = run(m, f"{c0['case_uid']}#{label}", broken, fault0, SYNTH)
        rf["context_origin"] = "SYNTHETIC_TEST_CONTEXT + deliberately invalid dispatch"
        rf["build"] = "frozen_for_reported_RQs"
        rn = run(m_release, f"{c0['case_uid']}#{label}", broken, fault0, SYNTH)
        rn["context_origin"] = "SYNTHETIC_TEST_CONTEXT + deliberately invalid dispatch"
        rn["build"] = "R26_v2_release"
        pass2.extend([rf, rn])
        print(f"  {label:<38} frozen={rf['route']:<19} errors={rf['guard_errors']}")
        print(f"  {'':38} R26v2 ={rn['route']:<19} errors={rn['guard_errors']}")

    gen = PKG / "_generated"
    gen.mkdir(exist_ok=True)
    (gen / "smoke_test_output.json").write_text(json.dumps({
        "dispatches_are": "rule-derived constructions, NOT model output",
        "note": "smoke-test only; not a paper denominator",
        "pass1_as_reported": pass1,
        "pass2_context_added": pass2[:len(cases)],
        "pass3_broken_dispatch_frozen_vs_release": pass2[len(cases):],
    }, ensure_ascii=False, indent=2), encoding="utf8")

    frozen_rows = pass1 + pass2[:len(cases)] + pass2[len(cases):][0::2]
    release_rows = pass2[len(cases):][1::2]
    routes = {r["route"] for r in pass1 + pass2[:len(cases)]}
    ok = (len(pass1) == len(cases) and len(pass2) == len(cases) + 4
          and routes <= {"ACCEPT", "REVIEW", "TARGETED_REPLAN", "ESCALATE", "EXECUTION_RECOVERY"}
          and any(r["route"] == "ESCALATE" for r in pass1 + pass2)
          and any(r["route"] == "EXECUTION_RECOVERY" for r in release_rows))
    print(f"\n{'PASS' if ok else 'FAIL'}: {len(pass1) + len(pass2)} chain executions")
    print(f"  as-reported / context-added branches: {sorted(routes)}")
    print(f"  R26 v2 reaches EXECUTION_RECOVERY on the invalid crew ID: "
          f"{any(r['route'] == 'EXECUTION_RECOVERY' for r in release_rows)}")
    print("Output structure: patches / errors / pre+post violations / route all present.")
    print(f"artefact written to {gen}")
    print("Reminder: demo output is a smoke test, not evidence of dispatch quality.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
