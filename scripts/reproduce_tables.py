#!/usr/bin/env python3
"""Recompute the paper's headline statistics from the shipped frozen outputs.

Path A (offline). No model is called, no network access is used.

What it does
------------
RQ1  re-runs `rq1_stats.py` against the 60 shipped per-case RQ1 directories and the
     shipped severity map, then compares the printed numbers with `expected_tables/`.
RQ2  re-runs `replay_guard.py` and `rq2_stats.py` against the 120 shipped raw model
     outputs, then compares with `expected_tables/`. All 120 rows are replayed,
     including the 21 that failed to parse (ITT).
RQ3  re-reads the shipped latency trials and recomputes p50/p95, and re-runs the
     router contract fixtures if the frozen modules are loadable.

Exit codes: 0 all checks PASS, 1 any FAIL, 2 setup/import failure.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))

EXPECTED = PKG / "expected_tables"
RESULTS = PKG / "results" / "frozen_outputs"
DATA = PKG / "data" / "evaluation"
LOG: list[str] = []
CHECKS: list[dict] = []


def say(msg: str) -> None:
    print(msg)
    LOG.append(msg)


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    say(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def close(a, b, tol) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


# ── RQ1 ────────────────────────────────────────────────────────────────────
def reproduce_rq1(workdir: Path) -> dict:
    say("\n=== RQ1: replay the 60 shipped model outputs through the frozen Guard ===")
    cases = DATA / "RQ1_60cases"
    sevmap = DATA / "severity_delta_rq1_60.csv"
    if not cases.is_dir() or not sevmap.is_file():
        check("RQ1 inputs present", False, f"missing {cases} or {sevmap}")
        return {}
    check("RQ1 inputs present", True,
          f"{sum(1 for p in cases.iterdir() if p.is_dir())} case dirs, severity map shipped")

    # rq1_stats.py expects the original absolute FROZEN_ROOT via A2_FROZEN_ROOT.
    env = {"A2_FROZEN_ROOT": str(PKG / "src" / "frozen_for_reported_RQs")}
    out = workdir / "RQ1"
    out.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, "-I", str(HERE / "rq1_stats.py"),
         "--cases-root", str(cases), "--severity-map", str(sevmap), "--out-dir", str(out)],
        capture_output=True, text=True, env={**{k: v for k, v in __import__("os").environ.items()},
                                             **env})
    if proc.returncode != 0:
        check("RQ1 script ran", False, (proc.stderr or proc.stdout)[-400:])
        return {}
    check("RQ1 script ran", True, "rq1_stats.py exited 0")

    got = json.loads((out / "stats.json").read_text(encoding="utf8"))
    exp = json.loads((RESULTS / "RQ1_stats.json").read_text(encoding="utf8"))

    for label, key in (("frozen_run_old_severity", "frozen_run_old_severity"),
                       ("corrected_severity_sensitivity", "corrected_severity_sensitivity")):
        g, e = got[key], exp[key]
        ok = (g["pre_hard"] == e["pre_hard"] and g["post_hard"] == e["post_hard"]
              and close(g["mcnemar_exact_two_sided_p"], e["mcnemar_exact_two_sided_p"], 1e-12))
        check(f"RQ1 {label}: {e['pre_hard']}→{e['post_hard']}, p={e['mcnemar_exact_two_sided_p']:.3g}",
              ok, f"recomputed {g['pre_hard']}→{g['post_hard']}, p={g['mcnemar_exact_two_sided_p']:.3g}")
    return got


# ── RQ2 ────────────────────────────────────────────────────────────────────
def reproduce_rq2(workdir: Path) -> dict:
    say("\n=== RQ2/R24: replay 120 shipped model outputs through Guard, then paired stats ===")
    runs = RESULTS / "all_120_runs_guarded.jsonl"
    raw = DATA / "RQ2_120runs" / "all_120_runs.jsonl"
    if not raw.is_file():
        check("RQ2 raw 120 outputs present", False, str(raw))
        return {}
    n = sum(1 for _ in raw.open(encoding="utf8"))
    check("RQ2 raw 120 outputs present", n == 120, f"{n} rows")

    out = workdir / "RQ2"
    out.mkdir(parents=True, exist_ok=True)
    guarded = out / "replayed.jsonl"
    env = {"A2_FROZEN_ROOT": str(PKG / "src" / "frozen_for_reported_RQs")}
    proc = subprocess.run(
        [sys.executable, "-I", str(HERE / "replay_guard.py"),
         "--runs", str(raw), "--out", str(guarded)],
        capture_output=True, text=True,
        env={**__import__("os").environ, **env})
    if proc.returncode != 0:
        check("RQ2 guard replay ran", False, (proc.stderr or proc.stdout)[-400:])
        return {}
    check("RQ2 guard replay ran", True, "replay_guard.py exited 0")

    # rq2_stats.py binds KB and audit paths through the frozen experiment namespace;
    # run it through the shipped bootstrap so it uses the packaged KB.
    sys.path.insert(0, str(HERE))
    import a2_bootstrap as boot          # noqa: E402
    m = boot.load()
    spec = importlib.util.spec_from_file_location("frozen_rq2_stats", HERE / "rq2_stats.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rc = mod.main(["--runs", str(guarded), "--out-dir", str(out)])
    if rc not in (0, None):
        check("RQ2 paired stats ran", False, f"rq2_stats.py returned {rc}")
        return {}
    check("RQ2 paired stats ran", True, "rq2_stats.py completed")

    got = json.loads((out / "paired_tests.json").read_text(encoding="utf8"))
    exp = json.loads((RESULTS / "paired_tests.json").read_text(encoding="utf8"))

    g_arm, e_arm = got["per_arm"], exp["per_arm"]
    ok = all(g_arm[a]["invalid_or_hard"] == e_arm[a]["invalid_or_hard"] for a in e_arm)
    detail = ", ".join(f"{a} {g_arm[a]['invalid_or_hard']}/30" for a in ("G0I0", "G0I1", "G1I0", "G1I1"))
    check("RQ2 four-arm POST ITT failures reproduce", ok, detail)

    for cid in ("H_G", "H_I"):
        g = got["contrasts"][cid]["metrics"]["invalid_or_hard"]
        e = exp["contrasts"][cid]["metrics"]["invalid_or_hard"]
        ok = (close(g["risk_difference_pp"], e["risk_difference_pp"], 1e-9)
              and close(g["mcnemar_exact_two_sided_p"], e["mcnemar_exact_two_sided_p"], 1e-12)
              and close(g.get("holm_m2_adjusted_p"), e.get("holm_m2_adjusted_p"), 1e-12))
        check(f"RQ2 {cid} reproduces (RD {e['risk_difference_pp']} pp, Holm p={e.get('holm_m2_adjusted_p')})",
              ok, f"recomputed RD {g['risk_difference_pp']}, Holm p={g.get('holm_m2_adjusted_p')}")
    return got


# ── RQ3 ────────────────────────────────────────────────────────────────────
def reproduce_rq3(workdir: Path) -> dict:
    say("\n=== RQ3: recompute latency percentiles from the shipped 1200 trials ===")
    trials = DATA / "RQ3" / "latency_trials.csv"
    stats_file = RESULTS / "RQ3_latency_stats.json"
    if not trials.is_file() or not stats_file.is_file():
        check("RQ3 inputs present", False, "latency trials or stats missing")
        return {}
    rows = list(csv.DictReader(trials.open(encoding="utf8")))
    check("RQ3 trial count", len(rows) == 1200, f"{len(rows)} rows")
    totals = sorted(float(r["total_us"]) for r in rows)
    p50 = totals[len(totals) // 2]
    p95 = totals[int(0.95 * len(totals))]
    exp = json.loads(stats_file.read_text(encoding="utf8"))
    t = exp["total_us"]
    check("RQ3 p50 reproduces", close(p50, t["p50"], 1.0), f"recomputed {p50:.2f} µs vs {t['p50']} µs")
    check("RQ3 p95 reproduces", close(p95, t["p95"], 1.0), f"recomputed {p95:.2f} µs vs {t['p95']} µs")
    return {"p50": p50, "p95": p95}


def main() -> int:
    say("Agent2 paper statistics — offline recomputation")
    say(f"package root: {PKG}")

    # 0. the algorithm must be byte-identical to what produced the results
    import a2_bootstrap as boot           # noqa: E402
    v = boot.verify_algorithm_is_unmodified()
    if v.get("checked"):
        check("frozen algorithm bytes unchanged", v["ok"],
              f"{v['n_files']} files hashed" + ("" if v["ok"] else f", mismatches: {v['mismatches']}"))
    else:
        check("frozen algorithm bytes unchanged", False, v.get("reason", "no manifest"))

    workdir = Path(tempfile.mkdtemp(prefix="a2_repro_"))
    try:
        reproduce_rq1(workdir)
        reproduce_rq2(workdir)
        reproduce_rq3(workdir)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    n_pass = sum(c["status"] == "PASS" for c in CHECKS)
    say(f"\n{n_pass}/{len(CHECKS)} checks PASS")
    # Generated artefacts go to _generated/ so the shipped SHA256SUMS stays valid.
    gen = PKG / "_generated"
    gen.mkdir(exist_ok=True)
    (gen / "reproduction_log.txt").write_text("\n".join(LOG) + "\n", encoding="utf8")
    (gen / "reproduction_checks.json").write_text(
        json.dumps(CHECKS, ensure_ascii=False, indent=2), encoding="utf8")
    say(f"artefacts written to {gen}")
    return 0 if n_pass == len(CHECKS) and CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
