#!/usr/bin/env python3
"""R27 — record the crew each release actually emits for the severity>=4 rows.

Shows what the P5 issue means in output terms: same POST violation counts, different
crew roster. Stdlib only.
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, sys
from pathlib import Path


def boot(pkg, version, tag):
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"pc_{tag}", pkg / "scripts" / "a2_bootstrap.py")
    b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
    return b.load(b.FROZEN if version == "frozen" else b.RELEASE, b.KB)


def rows(pkg):
    out = []
    for p in sorted((pkg / "data/evaluation/RQ1_60cases").iterdir()):
        if p.is_dir():
            c = json.loads((p / "raw_candidate.json").read_text()); c = c.get("final_dispatch") or c
            out.append(("RQ1_real", p.name, c, json.loads((p / "source_input.json").read_text())))
    for line in (pkg / "data/evaluation/RQ2_120runs/all_120_runs.jsonl").read_text().splitlines():
        if not line.strip(): continue
        r = json.loads(line)
        if r.get("parse_status") == "success" and r.get("candidate"):
            out.append(("R24_real", r["run_id"], r["candidate"], r["fault"]))
    for r in csv.DictReader(open(pkg / "data/evaluation/R25_guard_router/scenario_manifest.csv", encoding="utf-8-sig")):
        out.append(("R25_locked", r["scenario_id"], json.loads(r["candidate_json"]),
                    {"type": r["fault_type"], "severity": int(r["severity"]), "mechanism": r["mechanism"]}))
    return out


def main(argv):
    pkg = Path(argv[1]).resolve(); dest = Path(argv[2])
    ms = {"frozen": boot(pkg, "frozen", "f"),
          "shipped_r26": boot(pkg, "r26", "s"),
          "candidate_r26": boot(Path(argv[3]).resolve(), "r26", "c")}
    out = []
    for ds, rid, c, fault in rows(pkg):
        if int(fault.get("severity", 0)) < 4:
            continue
        row = {"dataset": ds, "id": rid, "severity": fault.get("severity"), "crew_in": c.get("crew")}
        for name, m in ms.items():
            CD = m["CandidateDispatch"]
            cand = CD(primary=c.get("primary", "") or "", support=tuple(c.get("support") or ()),
                      crew=c.get("crew", "") or "", engineer=c.get("engineer", "") or "",
                      escalation=c.get("escalation", "") or "", actions=tuple(c.get("actions") or ()),
                      confidence=float(c.get("confidence", 0) or 0))
            g = m["GuardPipeline"]().apply(cand, fault)
            row[f"crew_out_{name}"] = g.candidate.crew
        out.append(row)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n"); w.writeheader(); w.writerows(out)
    changed = [r for r in out if r["crew_out_shipped_r26"] != "CREW_EMERGENCY"]
    print(json.dumps({"severity_ge4_rows": len(out),
                      "shipped_r26_keeps_non_emergency": len(changed),
                      "candidate_keeps_non_emergency": sum(1 for r in out if r["crew_out_candidate_r26"] != "CREW_EMERGENCY")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
