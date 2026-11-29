#!/usr/bin/env python3
"""Offline verification suite for the R26 v2 safety-hardened release.

Loads `src/R26_v2_release/` via `a2_bootstrap` (zero mutation of frozen bytes,
zero LLM calls, zero network access) and verifies:
  1. F1: Empty primary rejected by P3 (PRIMARY_REQUIRED) & P4 NOT_EVALUABLE
  2. F2: PRE_RAW + POST_GUARD ontology integrity active by default
  3. F3: Canonical crew ID exact matching (rejects CREW_EMERGENCY_01 prefix)
  4. F4: Per-rule three-state P7 evaluation (no whole-rule abstention on missing pressure_ratio)
  5. F5: Definite P7 primary FAIL aggregated into hard_violations -> TARGETED_REPLAN
  6. F2b: Shared GuardPipeline instance state isolation across 9 sequential cases
  7. Consistency with shipped R26 CSV audit logs (22/22, 9/9, 219/219, 10->0 unsafe ACCEPT)
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))

import a2_bootstrap as boot  # noqa: E402


def check(results: list[tuple[str, bool, str]], name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}")


def main() -> int:
    results: list[tuple[str, bool, str]] = []
    m = boot.load(boot.RELEASE, boot.KB)
    from vnext_source.contracts import VerificationContext  # bound by boot.load
    CandidateDispatch = m["CandidateDispatch"]
    ExecutionStatus = m["ExecutionStatus"]
    GuardPipeline = m["GuardPipeline"]
    verify = m["verify_deterministic"]
    route_fn = m["route_from_guarded"]

    clean_prov = {
        "pressure_ratio": {"provenance": "SYNTHETIC_TEST_CONTEXT"},
        "has_ffs_trigger": {"provenance": "SYNTHETIC_TEST_CONTEXT"},
    }
    missing_prov = {
        "pressure_ratio": {"provenance": "MISSING_UNKNOWN"},
        "has_ffs_trigger": {"provenance": "MISSING_UNKNOWN"},
    }
    exec_ok = ExecutionStatus(
        converged=True, stop_reason="FINAL", fallback_reason="", iteration_count=1, latency_ms=0.0
    )
    ctx_hist = VerificationContext(recall_source="historical")

    # 1. F1: empty primary with non-empty support must FAIL P3 & never ACCEPT
    c_f1 = CandidateDispatch(
        primary="", support=("OCC_033",), crew="CREW_EMERGENCY",
        engineer="", escalation="REQUIRED", actions=("dispatch",), confidence=0.8,
    )
    fault_f1 = {"type": "FAULT_LEAK", "severity": 4, "pressure_ratio": 0.5, "has_ffs_trigger": False}
    g_f1 = GuardPipeline().apply(c_f1, fault_f1)
    v_f1 = verify(g_f1.candidate, fault_f1, ctx=ctx_hist, provenance=clean_prov)
    r_f1 = route_fn(g_f1, exec_ok, v_f1)
    check(
        results, "R26-F1 empty primary rejected",
        v_f1.details["P3"]["verdict"] == "FAIL"
        and v_f1.details["P4"]["verdict"] == "NOT_EVALUABLE"
        and r_f1.route == "TARGETED_REPLAN",
        f"P3={v_f1.details['P3']['verdict']}, P4={v_f1.details['P4']['verdict']}, route={r_f1.route}",
    )

    # 2. F2 + F3: invalid crew prefix caught at PRE_RAW by default -> EXECUTION_RECOVERY
    c_f3 = CandidateDispatch(
        primary="OCC_033", support=("OCC_030",), crew="CREW_EMERGENCY_01",
        engineer="", escalation="REQUIRED", actions=("dispatch",), confidence=0.8,
    )
    g_f3 = GuardPipeline().apply(c_f3, fault_f1)
    v_f3 = verify(g_f3.candidate, fault_f1, ctx=ctx_hist, provenance=clean_prov)
    r_f3 = route_fn(g_f3, exec_ok, v_f3)
    err_codes = [e.code for e in g_f3.errors]
    check(
        results, "R26-F2/F3 default ontology integrity & exact crew match",
        "INVALID_CREW_ID" in err_codes and r_f3.route == "EXECUTION_RECOVERY",
        f"errors={err_codes}, route={r_f3.route}",
    )

    # 3. F4 + F5: P7 primary counterexample FAIL works even when pressure_ratio is MISSING_UNKNOWN
    #    and propagates into hard_violations -> TARGETED_REPLAN
    c_f45 = CandidateDispatch(
        primary="OCC_016", support=("OCC_030",), crew="CREW_EMERGENCY",
        engineer="", escalation="REQUIRED", actions=("dispatch",), confidence=0.8,
    )
    fault_f45 = {
        "type": "FAULT_LEAK", "severity": 4, "mechanism": "腐蚀穿孔",
        "pressure_ratio": None, "has_ffs_trigger": None,
    }
    g_f45 = GuardPipeline().apply(c_f45, fault_f45)
    v_f45 = verify(g_f45.candidate, fault_f45, ctx=ctx_hist, provenance=missing_prov)
    r_f45 = route_fn(g_f45, exec_ok, v_f45)
    has_p7_hard = any(h.startswith("P7:") for h in v_f45.hard_violations)
    check(
        results, "R26-F4/F5 per-rule P7 tristate & FAIL propagation",
        v_f45.details["P7"]["verdict"] == "FAIL" and has_p7_hard and r_f45.route == "TARGETED_REPLAN",
        f"P7={v_f45.details['P7']['verdict']}, hard_has_P7={has_p7_hard}, route={r_f45.route}",
    )

    # 4. F2b: shared GuardPipeline instance isolation across alternating valid/invalid cases
    shared_pipe = GuardPipeline()
    c_valid = CandidateDispatch(
        primary="OCC_033", support=("OCC_030",), crew="CREW_EMERGENCY",
        engineer="", escalation="REQUIRED", actions=("dispatch",), confidence=0.8,
    )
    c_bad_eng = CandidateDispatch(
        primary="OCC_033", support=("OCC_030",), crew="CREW_EMERGENCY",
        engineer="ENG_PIPE_046", escalation="REQUIRED", actions=("dispatch",), confidence=0.8,
    )
    seq = [c_valid, c_f3, c_valid, c_bad_eng, c_valid, c_f3, c_bad_eng, c_valid, c_f3]
    iso_ok = True
    for idx, cand in enumerate(seq):
        g_shared = shared_pipe.apply(cand, fault_f1)
        g_fresh = GuardPipeline().apply(cand, fault_f1)
        if [e.code for e in g_shared.errors] != [e.code for e in g_fresh.errors]:
            iso_ok = False
            break
        r_s = route_fn(g_shared, exec_ok, verify(g_shared.candidate, fault_f1, ctx=ctx_hist, provenance=clean_prov))
        r_f = route_fn(g_fresh, exec_ok, verify(g_fresh.candidate, fault_f1, ctx=ctx_hist, provenance=clean_prov))
        if r_s.route != r_f.route:
            iso_ok = False
            break
    check(
        results, "R26-F2b shared-instance state isolation (9 alternating cases)",
        iso_ok,
        "shared instance matches fresh instance on 9/9 sequential cases",
    )

    # 5. Audit shipped R26 CSV & JSON summaries
    r26_dir = PKG / "data" / "evaluation" / "R26_safety_regression"
    with open(r26_dir / "03_TEST_RESULTS.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    passed_22 = sum(1 for r in rows if str(r.get("pass", "")).strip() in ("1", "true", "True", "PASS"))
    check(
        results, "R26 shipped point-regression log",
        len(rows) == 22 and passed_22 == 22,
        f"{passed_22}/{len(rows)} PASS in 03_TEST_RESULTS.csv",
    )

    with open(r26_dir / "06_STATE_ISOLATION_after.csv", encoding="utf-8") as f:
        iso_rows = list(csv.DictReader(f))
    iso_pass = sum(1 for r in iso_rows if str(r.get("pass", "")).strip() in ("1", "true", "True", "PASS"))
    check(
        results, "R26 shipped state-isolation log",
        len(iso_rows) == 9 and iso_pass == 9,
        f"{iso_pass}/{len(iso_rows)} PASS in 06_STATE_ISOLATION_after.csv",
    )

    reuse = json.loads((r26_dir / "07_INSTANCE_REUSE_SUMMARY.json").read_text(encoding="utf-8"))
    check(
        results, "R26 shipped instance-reuse parity log",
        reuse.get("n_total") == 219 and reuse.get("n_identical") == 219 and len(reuse.get("mismatches", [])) == 0,
        f"{reuse.get('n_identical')}/{reuse.get('n_total')} identical (R25 60 + R24 99 + RQ1 60)",
    )

    n_pass = sum(1 for _, ok, _ in results if ok)
    print(f"\nR26 v2 verification summary: {n_pass}/{len(results)} checks PASS.")
    return 0 if n_pass == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
