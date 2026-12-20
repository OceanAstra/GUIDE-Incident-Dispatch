#!/usr/bin/env python3
"""R27 T2 — 2x2 {guard version} x {verifier version} post-hard matrix on 219 rows.

Separates "detector changed" from "repairer changed". Same archived row, same fault.
Stdlib only, no model.
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, sys
from pathlib import Path


def boot_for(pkg: Path, version: str):
    """Fresh module namespace per version; separate processes avoided via unique pkg name."""
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"b_{version}", pkg / "scripts" / "a2_bootstrap.py")
    b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
    root = b.FROZEN if version == "frozen" else b.RELEASE
    m = b.load(root, b.KB)
    return m


def rows(pkg: Path):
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
    pkg = Path(argv[1]).resolve(); dest = Path(argv[2])
    data = rows(pkg)
    guards, vers = {}, {}
    guards["frozen"] = boot_for(pkg, "frozen")
    guards["r26"] = boot_for(pkg, "r26")

    out = []
    for ds, rid, c, fault, prov in data:
        row = {"dataset": ds, "id": rid}
        for gv in ("frozen", "r26"):
            m = guards[gv]
            CD = m["CandidateDispatch"]
            cand = CD(primary=c.get("primary", "") or "", support=tuple(c.get("support") or ()),
                      crew=c.get("crew", "") or "", engineer=c.get("engineer", "") or "",
                      escalation=c.get("escalation", "") or "", actions=tuple(c.get("actions") or ()),
                      confidence=float(c.get("confidence", 0) or 0))
            g = m["GuardPipeline"]().apply(cand, fault)
            row[f"guarded_{gv}"] = {"primary": g.candidate.primary, "support": list(g.candidate.support),
                                    "crew": g.candidate.crew, "escalation": g.candidate.escalation,
                                    "engineer": g.candidate.engineer}
            for vv in ("frozen", "r26"):
                mm = guards[vv]
                CDv = mm["CandidateDispatch"]
                gc = row[f"guarded_{gv}"]
                gcand = CDv(primary=gc["primary"], support=tuple(gc["support"]), crew=gc["crew"],
                            engineer=gc["engineer"], escalation=gc["escalation"],
                            actions=tuple(c.get("actions") or ()), confidence=float(c.get("confidence", 0) or 0))
                v = mm["verify_deterministic"](gcand, fault, None, prov)
                row[f"post_{gv}_guard_{vv}_verify"] = len(v.hard_violations)
                row[f"rules_{gv}_{vv}"] = "|".join(sorted({h.split(":")[0] for h in v.hard_violations}))
        out.append(row)

    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n"); w.writeheader(); w.writerows(out)
    print(json.dumps({"n": len(out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
