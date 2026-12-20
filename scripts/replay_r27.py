#!/usr/bin/env python3
"""R27 T2 — replay the same 219 archived candidates through ONE version.

Inputs are the frozen archive already shipped in the packet:
  R25_locked   60  data/evaluation/R25_guard_router/scenario_manifest.csv
  R24_real     99  data/evaluation/RQ2_120runs/all_120_runs.jsonl (parse_status==success)
  RQ1_real     60  data/evaluation/RQ1_60cases/*/raw_candidate.json + source_input.json

Nothing is generated, no model is called. Each row is the *same* candidate, fault
and provenance in every run; only the loaded algorithm root changes.

Usage:
  python3 -I r27_replay_version.py --pkg <workcopy> --version frozen|r26 --out <csv>

NUMPY-FREE, STDLIB ONLY.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

FIELDS = ("primary", "support", "crew", "engineer", "escalation", "actions", "confidence")
MISSING_PROV = {
    "pressure_ratio": {"provenance": "MISSING_UNKNOWN"},
    "has_ffs_trigger": {"provenance": "MISSING_UNKNOWN"},
}


def load_bootstrap(pkg: Path):
    sys.path.insert(0, str(pkg / "scripts"))
    import importlib.util as ilu
    spec = ilu.spec_from_file_location("a2_local_bootstrap", pkg / "scripts" / "a2_bootstrap.py")
    boot = ilu.module_from_spec(spec)
    spec.loader.exec_module(boot)
    return boot


def rows_rq1(pkg: Path) -> list[dict]:
    out = []
    root = pkg / "data" / "evaluation" / "RQ1_60cases"
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        parts = d.name.split("_")
        fam, num = "_".join(parts[1:-1]), parts[-1]
        cand = json.loads((d / "raw_candidate.json").read_text(encoding="utf-8"))
        cand = cand.get("final_dispatch") or cand
        fault = json.loads((d / "source_input.json").read_text(encoding="utf-8"))
        out.append({
            "dataset": "RQ1_real",
            "id": d.name,
            "case_uid": f"PHMSA::{fam}::{num}",
            "candidate": cand,
            "fault": fault,
            # provenance.json ships uid/source only; field-level fallback is the
            # shipped `fault.get(field) is None` heuristic, same as rq1_stats.py.
            "provenance": None,
        })
    return out


def rows_r24(pkg: Path) -> list[dict]:
    out = []
    path = pkg / "data" / "evaluation" / "RQ2_120runs" / "all_120_runs.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("parse_status") != "success" or not r.get("candidate"):
            continue
        out.append({
            "dataset": "R24_real",
            "id": r["run_id"],
            "case_uid": r["case_uid"],
            "candidate": r["candidate"],
            "fault": r["fault"],
            "provenance": r.get("provenance"),
        })
    return out


def rows_r25(pkg: Path) -> list[dict]:
    out = []
    path = pkg / "data" / "evaluation" / "R25_guard_router" / "scenario_manifest.csv"
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            out.append({
                "dataset": "R25_locked",
                "id": r["scenario_id"],
                "case_uid": r["case_uid"],
                "candidate": json.loads(r["candidate_json"]),
                "fault": {
                    "type": r["fault_type"],
                    "severity": int(r["severity"]),
                    "mechanism": r["mechanism"],
                },
                "provenance": MISSING_PROV,
            })
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkg", required=True)
    ap.add_argument("--version", choices=("frozen", "r26", "r27"), required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    pkg = Path(a.pkg).resolve()
    boot = load_bootstrap(pkg)
    root = pkg / "src/R27_release" if a.version == "r27" else (boot.FROZEN if a.version == "frozen" else boot.RELEASE)
    m = boot.load(root, boot.KB)
    CD = m["CandidateDispatch"]
    ES = m["ExecutionStatus"]
    verify = m["verify_deterministic"]
    Guard = m["GuardPipeline"]
    route_fn = m["route_from_guarded"]

    rows = rows_rq1(pkg) + rows_r24(pkg) + rows_r25(pkg)
    out = []
    for r in rows:
        c = r["candidate"]
        cand = CD(
            primary=c.get("primary", "") or "",
            support=tuple(c.get("support") or ()),
            crew=c.get("crew", "") or "",
            engineer=c.get("engineer", "") or "",
            escalation=c.get("escalation", "") or "",
            actions=tuple(c.get("actions") or ()),
            confidence=float(c.get("confidence", 0) or 0),
        )
        fault = r["fault"]
        prov = r["provenance"]
        pre = verify(cand, fault, None, prov)
        g = Guard().apply(cand, fault)
        post = verify(g.candidate, fault, None, prov)
        route = route_fn(g, ES(converged=True, stop_reason="FINAL", fallback_reason="",
                               iteration_count=1, latency_ms=0.0), post)
        out.append({
            "dataset": r["dataset"],
            "id": r["id"],
            "case_uid": r["case_uid"],
            "version": a.version,
            "pre_hard_n": len(pre.hard_violations),
            "pre_hard": int(bool(pre.hard_violations)),
            "pre_p2": int(any(h.startswith("P2") for h in pre.hard_violations)),
            "pre_p4": int(any(h.startswith("P4") for h in pre.hard_violations)),
            "pre_p7": int(any(h.startswith("P7") for h in pre.hard_violations)),
            "pre_verdicts": "|".join(f"{k}:{v.get('verdict')}" for k, v in sorted(pre.details.items())),
            "post_hard_n": len(post.hard_violations),
            "post_hard": int(bool(post.hard_violations)),
            "patches": len(g.patches),
            "patch_rules": "|".join(p.rule_id for p in g.patches),
            "route": route.route,
            "guard_errors": "|".join(e.code for e in g.errors),
            "original_route": route.route,
        })

    dest = Path(a.out)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print(json.dumps({"version": a.version, "root": str(root), "n": len(out), "out": str(dest)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
