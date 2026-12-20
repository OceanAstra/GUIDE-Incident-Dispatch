#!/usr/bin/env python3
"""R27-Final T2: local pipeline latency, three versions, same inputs/order/boundary.

Measured per candidate:
  pipeline_us = verify(raw) + Guard.apply + verify(post) + route
  guard_us    = Guard.apply only

Timing excludes KB load, candidate construction, logging, disk IO, LLM.
Guard instance lifecycle: one fresh GuardPipeline per candidate for all versions.
Warmup 20 candidates, then 219 x N rounds. Raw per-measurement rows are written.

Usage: python3 -I r27v2_latency.py <pkg> <version:frozen|r26> <label> <rounds> <out_csv> <summary_json>
"""
from __future__ import annotations
import csv, importlib.util as ilu, json, statistics, sys, time
from pathlib import Path


def boot(pkg, version, tag):
    pkg = Path(pkg).resolve()
    sys.path.insert(0, str(pkg / "scripts"))
    spec = ilu.spec_from_file_location(f"lat_{tag}", pkg / "scripts" / "a2_bootstrap.py")
    b = ilu.module_from_spec(spec); spec.loader.exec_module(b)
    return b, b.load(b.FROZEN if version == "frozen" else b.RELEASE, b.KB)


def rows(pkg):
    pkg = Path(pkg)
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


def pct(v, q):
    v = sorted(v); k = (len(v) - 1) * q; lo = int(k); hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def main(argv):
    pkg, version, label, rounds, out_csv, out_json = argv[1], argv[2], argv[3], int(argv[4]), argv[5], argv[6]
    _, m = boot(pkg, version, label)
    CD, ES = m["CandidateDispatch"], m["ExecutionStatus"]
    verify, Guard, route_fn = m["verify_deterministic"], m["GuardPipeline"], m["route_from_guarded"]
    data = rows(pkg)

    def mk(c):
        return CD(primary=c.get("primary", "") or "", support=tuple(c.get("support") or ()),
                  crew=c.get("crew", "") or "", engineer=c.get("engineer", "") or "",
                  escalation=c.get("escalation", "") or "", actions=tuple(c.get("actions") or ()),
                  confidence=float(c.get("confidence", 0) or 0))

    built = [(ds, rid, mk(c), f, pv) for ds, rid, c, f, pv in data]

    # warmup: 20 candidates
    for ds, rid, cand, fault, prov in built[:20]:
        pre = verify(cand, fault, None, prov)
        g = Guard().apply(cand, fault)
        post = verify(g.candidate, fault, None, prov)
        route_fn(g, ES(True, "FINAL", "", 1, 0.0), post)

    per_round_medians = []
    recs = []
    for rnd in range(rounds):
        pipe, guard_only = [], []
        for ds, rid, cand, fault, prov in built:
            t0 = time.perf_counter_ns()
            pre = verify(cand, fault, None, prov)
            g = Guard().apply(cand, fault)
            post = verify(g.candidate, fault, None, prov)
            route = route_fn(g, ES(True, "FINAL", "", 1, 0.0), post)
            t1 = time.perf_counter_ns()
            g2t0 = time.perf_counter_ns()
            Guard().apply(cand, fault)
            g2t1 = time.perf_counter_ns()
            pu = (t1 - t0) / 1000.0
            gu = (g2t1 - g2t0) / 1000.0
            pipe.append(pu); guard_only.append(gu)
            recs.append(dict(label=label, round=rnd, dataset=ds, id=rid,
                             pipeline_us=round(pu, 3), guard_us=round(gu, 3)))
        per_round_medians.append(statistics.median(pipe))

    dest = Path(out_csv); dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(recs[0]), lineterminator="\n"); w.writeheader(); w.writerows(recs)

    pipe = [r["pipeline_us"] for r in recs]; guard = [r["guard_us"] for r in recs]
    summ = {
        "label": label, "version": version, "rounds": rounds, "n_samples": len(pipe),
        "n_candidates_per_round": len(built), "warmup": 20,
        "guard_lifecycle": "fresh GuardPipeline per candidate",
        "pipeline": {"p50_us": round(pct(pipe, .50), 3), "p95_us": round(pct(pipe, .95), 3),
                     "p99_us": round(pct(pipe, .99), 3),
                     "mean_us": round(statistics.fmean(pipe), 3),
                     "per_round_median_us": [round(x, 3) for x in per_round_medians]},
        "guard_only": {"p50_us": round(pct(guard, .50), 3), "p95_us": round(pct(guard, .95), 3),
                       "p99_us": round(pct(guard, .99), 3), "mean_us": round(statistics.fmean(guard), 3)},
        "boundary": "verify(raw)+Guard.apply+verify(post)+route; excludes KB load, construction, IO, LLM",
    }
    Path(out_json).write_text(json.dumps(summ, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: summ[k] for k in ("label", "n_samples", "pipeline", "guard_only")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
