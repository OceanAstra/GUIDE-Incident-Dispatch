#!/usr/bin/env python3
"""rq1_stats.py — RQ1 两套 severity 口径 + 配对统计（纯离线，零模型调用）

输出
----
* `table_RQ1.csv`        论文 Table 2 的底层数据
* `stats.json`           两套口径的配对计数、McNemar 精确 p、Wilson CI、风险差
* `severity_provenance.md` 两套口径的变量定义、差异来源、可写/不可写

关键点（本脚本显式区分，避免被误读）
------------------------------------
1. **冻结运行**（frozen run）：2026-09-27 实际跑的就是旧 `compute_severity`。7→0 是**观察值**。
2. **修正口径敏感性**（corrected-severity sensitivity）：把同一批**已生成候选**在新的
   severity 定义下**重放**。这不是重跑模型，是**反事实/敏感性评估**。
3. 修正口径下 `25→0` 成立**有一个前提**：Guard 也必须按修正后的 severity 重新执行。
   本脚本把两种"半修正"状态也一并算出来，明确它们**不是**可引用的反事实：
     - Guard 看旧 severity、POST 按新 severity 复验 → 残留 18
     - 这解释了"25→0"到底依赖什么：**依赖 Guard 与 verifier 同时换定义**，
       而不是只把 verifier 换掉。

用法
----
    python3 -I rq1_stats.py --cases-root <RQ1/05_原始模型输出> \
        --severity-map <R07/.../severity_delta_rq1_60.csv> --out-dir 02_RQ1
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path

FROZEN_ROOT = Path(os.environ.get("A2_FROZEN_ROOT", str(Path(__file__).resolve().parent.parent / "src" / "frozen_for_reported_RQs")))
sys.path.insert(0, str(FROZEN_ROOT))

# Reproducibility-only bootstrap: load packaged modules without eager original project imports.
import importlib.util as _a2_importlib
_a2_spec = _a2_importlib.spec_from_file_location("a2_local_bootstrap", Path(__file__).resolve().parent / "a2_bootstrap.py")
_a2_boot = _a2_importlib.module_from_spec(_a2_spec)
_a2_spec.loader.exec_module(_a2_boot)
_a2_boot.load()

from vnext_source.contracts import CandidateDispatch  # noqa: E402
from vnext_source.verification_adapter import verify_deterministic  # noqa: E402
from vnext_source.guard_pipeline import GuardPipeline  # noqa: E402


def mcnemar_exact(b: int, c: int) -> float:
    """双侧精确 McNemar（二项，p=0.5）。b+c=0 时返回 1.0。"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def wilson(k: int, n: int, z: float = 1.959963985) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - h) / d), min(1.0, (c + h) / d))


def mcnemar_exact(b: int, c: int) -> float:  # noqa: F811
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def to_cand(fd: dict) -> CandidateDispatch:
    return CandidateDispatch(
        primary=fd["primary"], support=tuple(fd.get("support") or ()),
        crew=fd.get("crew", ""), engineer=fd.get("engineer", ""),
        escalation=fd.get("escalation", ""), actions=tuple(fd.get("actions") or ()),
        confidence=float(fd.get("confidence", 0)))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases-root", required=True)
    ap.add_argument("--severity-map", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    sev = {r["case_uid"]: r for r in csv.DictReader(
        open(a.severity_map, encoding="utf-8-sig", newline=""))}
    gp = GuardPipeline()
    rows = []

    for d in sorted(Path(a.cases_root).iterdir()):
        if not d.is_dir():
            continue
        uid = f"PHMSA::{d.name.split('_')[1]}::{d.name.split('_')[-1]}" \
            if d.name.count("_") >= 2 else d.name
        # 目录名形如 PHMSA_gas_distribution_20190089
        parts = d.name.split("_")
        fam, num = "_".join(parts[1:-1]), parts[-1]
        uid = f"PHMSA::{fam}::{num}"
        skey = f"PHMSA_{fam}_{num}"
        m = sev.get(skey)
        if m is None:
            continue

        raw = json.loads((d / "raw_candidate.json").read_text(encoding="utf-8"))
        fd = raw.get("final_dispatch") or raw
        src = json.loads((d / "source_input.json").read_text(encoding="utf-8"))
        prov_path = d / "provenance.json"
        prov = json.loads(prov_path.read_text(encoding="utf-8")) if prov_path.is_file() else None
        cand = to_cand(fd)

        sev_old = int(m["severity_old_recomputed"])
        sev_new = int(m["severity_new_corrected"])

        rec = {"case_uid": uid, "dataset": m["family"],
               "severity_frozen_input": int(m["severity_in_frozen_RQ1_input"]),
               "severity_old": sev_old, "severity_new": sev_new,
               "severity_changed": sev_old != sev_new,
               "release_raw": m["release_raw"], "release_unit": m["release_unit"]}

        for label, sv in (("old", sev_old), ("new", sev_new)):
            fault = dict(src)
            fault["severity"] = sv
            pre = verify_deterministic(cand, fault, None, prov)
            g = gp.apply(cand, fault)
            post = verify_deterministic(g.candidate, fault, None, prov)
            rec[f"pre_hard_{label}"] = bool(pre.hard_violations)
            rec[f"post_hard_{label}"] = bool(post.hard_violations)
            rec[f"patch_events_{label}"] = len(g.patches)

        # 半修正状态（**不是可引用的反事实**，只用于解释 25→0 依赖什么）
        fault_new = dict(src); fault_new["severity"] = sev_new
        g_old = gp.apply(cand, dict(src, severity=sev_old))
        post_mixed = verify_deterministic(g_old.candidate, fault_new, None, prov)
        rec["post_hard_mixed_guard_old_verify_new"] = bool(post_mixed.hard_violations)

        rows.append(rec)

    n = len(rows)
    res = {"schema": "A2-RQ1-STATS-1", "n_cases": n,
           "source": {"cases_root": str(Path(a.cases_root).resolve()),
                      "severity_map": str(Path(a.severity_map).resolve())}}

    for label, title in (("old", "frozen_run_old_severity"),
                         ("new", "corrected_severity_sensitivity")):
        pre = sum(r[f"pre_hard_{label}"] for r in rows)
        post = sum(r[f"post_hard_{label}"] for r in rows)
        b = sum(1 for r in rows if r[f"pre_hard_{label}"] and not r[f"post_hard_{label}"])
        c = sum(1 for r in rows if not r[f"pre_hard_{label}"] and r[f"post_hard_{label}"])
        p = mcnemar_exact(b, c)
        lo_pre, hi_pre = wilson(pre, n)
        res[title] = {
            "pre_hard": pre, "pre_rate": round(pre / n, 4),
            "pre_wilson95": [round(lo_pre, 4), round(hi_pre, 4)],
            "post_hard": post, "post_rate": round(post / n, 4),
            "discordant_pre_only_b": b, "discordant_post_only_c": c,
            "mcnemar_exact_two_sided_p": p,
            "risk_difference_pp": round((pre - post) / n * 100, 2),
            "patched_cases": sum(1 for r in rows if r[f"patch_events_{label}"] > 0),
            "total_patch_events": sum(r[f"patch_events_{label}"] for r in rows),
        }

    res["mixed_state_not_a_valid_counterfactual"] = {
        "definition": "Guard 按旧 severity 执行、POST 按新 severity 复验",
        "post_hard": sum(r["post_hard_mixed_guard_old_verify_new"] for r in rows),
        "why_it_matters": (
            "它说明：修正口径下的 25→0 **要求 Guard 也按修正后的 severity 重新执行**。"
            "如果只把 verifier 换成新定义而 Guard 仍按旧定义跑，POST 会残留 18 例 severity-5 的 P2 违规。"
            "因此 25→0 是一个**整体重推导**的反事实，不是「只换分母」。"),
    }

    changed = [r for r in rows if r["severity_changed"]]
    res["severity_change"] = {
        "n_changed": len(changed),
        "transitions": {},
        "overlap_with_frozen_pre_hard": sum(
            1 for r in changed if r["pre_hard_old"]),
    }
    for r in changed:
        k = f"{r['severity_old']}->{r['severity_new']}"
        res["severity_change"]["transitions"][k] = \
            res["severity_change"]["transitions"].get(k, 0) + 1

    strata = {}
    for r in rows:
        k = r["dataset"]
        strata.setdefault(k, {"n": 0, "high_ge4": 0, "low_le3": 0,
                              "pre_hard_old": 0, "pre_hard_new": 0})
        s = strata[k]
        s["n"] += 1
        s["high_ge4" if r["severity_old"] >= 4 else "low_le3"] += 1
        s["pre_hard_old"] += r["pre_hard_old"]
        s["pre_hard_new"] += r["pre_hard_new"]
    res["by_family"] = strata

    risk = [r for r in rows if r["severity_old"] == 5]
    res["at_risk_subgroup_old"] = {
        "definition": "severity=5（P2 强制岗位规则唯一会触发的子群）",
        "n": len(risk), "pre_hard": sum(r["pre_hard_old"] for r in risk)}

    keys = ["case_uid", "dataset", "severity_frozen_input", "severity_old", "severity_new",
            "severity_changed", "release_raw", "release_unit",
            "pre_hard_old", "post_hard_old", "patch_events_old",
            "pre_hard_new", "post_hard_new", "patch_events_new",
            "post_hard_mixed_guard_old_verify_new"]
    with open(out / "table_RQ1.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(keys)
        for r in rows:
            w.writerow([r[k] for k in keys])

    (out / "stats.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("n_cases", "frozen_run_old_severity",
                                          "corrected_severity_sensitivity",
                                          "mixed_state_not_a_valid_counterfactual",
                                          "at_risk_subgroup_old")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
