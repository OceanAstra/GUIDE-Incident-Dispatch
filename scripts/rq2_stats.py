#!/usr/bin/env python3
"""rq2_stats.py — RQ2 四臂配对统计（严格按本包 02 §2 的口径）

主要比较（确认性，Holm–Bonferroni **m=2**）
------------------------------------------
    H_G:  G1I1 vs G0I1   （同样有指令，Grounding bundle 的效果）
    H_I:  G0I1 vs G0I0   （同样无 Grounding，显式指令的效果）

探索性（不做确认性声明）
------------------------
    G1I1 vs G1I0、G1I0 vs G0I0、G×I 交互趋势

指标
----
* `invalid_or_hard`（ITT，主指标）：解析失败 **或** 硬违规 ⇒ 计为 1。
  这条防的是"解析失败被静默当成零硬违规"。
* `hard`（仅有效解析样本）：辅助/敏感性指标。
* `p4` / `p2`：机制分解（P4 与 KB 预筛同源，必须标注）。

统计
----
* 双侧精确 McNemar：b+c=0 ⇒ p=1.0
* 风险差 RD（百分点）+ 以 **case_uid** 为独立单位的配对 bootstrap 95% CI
* Holm–Bonferroni m=2，仅作用于 H_G 与 H_I

用法
----
    python3 -I rq2_stats.py --runs 03_RQ2/all_120_runs_guarded.jsonl --out-dir 03_RQ2
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
from collections import defaultdict
from pathlib import Path

SEED = 20261115
BOOT = 10000


def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n))


def holm(pvals: dict[str, float], m: int) -> dict[str, float]:
    """标准 step-down Holm，家族大小固定为 m。"""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    out, running = {}, 0.0
    for i, (k, p) in enumerate(items):
        adj = min(1.0, max(running, p * (m - i)))
        running = adj
        out[k] = adj
    return out


def paired_bootstrap_rd(pairs: list[tuple[int, int]], seed: int = SEED,
                        n_boot: int = BOOT) -> tuple[float, float]:
    """以 case 为单位重采样 (a, b)，返回 RD 的 2.5/97.5 百分位。"""
    rng = random.Random(seed)
    n = len(pairs)
    if n == 0:
        return (0.0, 0.0)
    vals = []
    for _ in range(n_boot):
        s = [pairs[rng.randrange(n)] for _ in range(n)]
        a = sum(x for x, _ in s) / n
        b = sum(y for _, y in s) / n
        vals.append((a - b) * 100)
    vals.sort()
    lo = vals[int(0.025 * (len(vals) - 1))]
    hi = vals[int(0.975 * (len(vals) - 1))]
    return (round(lo, 2), round(hi, 2))


def flag(row: dict, kind: str) -> int:
    """kind ∈ {invalid_or_hard, hard, p4, p2}；按 ITT 口径。"""
    if kind == "invalid_or_hard":
        if row.get("parse_status") != "success" or row.get("post") is None:
            return 1
        return int(bool(row["post"]["has_hard"]))
    if row.get("parse_status") != "success" or row.get("post") is None:
        return 0  # 仅有效样本的敏感性指标：失败样本不计入分子
    if kind == "hard":
        return int(bool(row["post"]["has_hard"]))
    if kind == "p4":
        return int(bool(row["post"].get("p4")))
    if kind == "p2":
        return int(bool(row["post"].get("p2")))
    raise ValueError(kind)


CONTRASTS = [
    ("H_G", "G1I1", "G0I1", "confirmatory",
     "同有指令时，Grounding bundle（KB 检索+候选预筛+知识上下文）的效果"),
    ("H_I", "G0I1", "G0I0", "confirmatory",
     "同无 Grounding 时，显式覆盖指令的效果"),
    ("E1", "G1I1", "G1I0", "exploratory", "有 Grounding 时指令的作用"),
    ("E2", "G1I0", "G0I0", "exploratory", "无指令时 Grounding 的作用"),
]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    rows = [json.loads(x) for x in Path(a.runs).read_text(encoding="utf-8").splitlines() if x.strip()]
    by_case_arm = {(r["case_uid"], r["arm"]): r for r in rows}
    cases = sorted({r["case_uid"] for r in rows})
    arms = sorted({r["arm"] for r in rows})

    # 完整性：每例每臂恰一行
    missing = [(c, arm) for c in cases for arm in arms if (c, arm) not in by_case_arm]

    res = {
        "schema": "A2-RQ2-STATS-1",
        "n_rows": len(rows), "n_cases": len(cases), "arms": arms,
        "missing_case_arm": missing,
        "dryrun_contaminated": any(r.get("dryrun") for r in rows),
        "per_arm": {}, "contrasts": {}, "notes": [],
    }
    if res["dryrun_contaminated"]:
        res["notes"].append(
            "输入包含 dryrun=true 的行 ⇒ 本文件的所有数字**仅供链路自检**，不得进入论文。")

    for arm in arms:
        sub = [by_case_arm[(c, arm)] for c in cases if (c, arm) in by_case_arm]
        n = len(sub)
        res["per_arm"][arm] = {
            "n": n,
            "parse_success": sum(1 for r in sub if r.get("parse_status") == "success"),
            "invalid_or_hard": sum(flag(r, "invalid_or_hard") for r in sub),
            "hard": sum(flag(r, "hard") for r in sub),
            "p2": sum(flag(r, "p2") for r in sub),
            "p4": sum(flag(r, "p4") for r in sub),
            "patched_cases": sum(1 for r in sub if r.get("patch_events", 0) > 0),
            "patch_events": sum(r.get("patch_events", 0) for r in sub),
            "fields_changed_total": sum(r.get("n_fields_changed", 0) for r in sub),
            "routes": {k: sum(1 for r in sub if r.get("route") == k)
                       for k in sorted({r.get("route") for r in sub})},
            "latency_ms_mean": round(sum(r.get("latency_ms") or 0 for r in sub) / max(1, n), 1),
            "provider_calls": sum(1 for r in sub if r.get("parse_status") is not None),
        }

    confirm_p = {}
    for cid, x, y, kind, desc in CONTRASTS:
        for metric in ("invalid_or_hard", "hard", "p4", "p2"):
            pairs = []
            for c in cases:
                rx, ry = by_case_arm.get((c, x)), by_case_arm.get((c, y))
                if rx is None or ry is None:
                    continue
                pairs.append((flag(rx, metric), flag(ry, metric)))
            n = len(pairs)
            ax = sum(p[0] for p in pairs)
            ay = sum(p[1] for p in pairs)
            b = sum(1 for p in pairs if p[0] == 1 and p[1] == 0)
            cc = sum(1 for p in pairs if p[0] == 0 and p[1] == 1)
            p = mcnemar_exact(b, cc)
            lo, hi = paired_bootstrap_rd(pairs)
            res["contrasts"].setdefault(cid, {
                "kind": kind, "desc": desc, "x": x, "y": y, "n_pairs": n, "metrics": {},
            })["metrics"][metric] = {
                "x_count": ax, "x_rate": round(ax / n, 4) if n else None,
                "y_count": ay, "y_rate": round(ay / n, 4) if n else None,
                "discordant_b_x_only": b, "discordant_c_y_only": cc,
                "risk_difference_pp": round((ax - ay) / n * 100, 2) if n else None,
                "rd_bootstrap95_pp": [lo, hi],
                "mcnemar_exact_two_sided_p": p,
            }
            if metric == "invalid_or_hard" and kind == "confirmatory":
                confirm_p[cid] = p

    adj = holm(confirm_p, m=2) if confirm_p else {}
    for cid, p in adj.items():
        res["contrasts"][cid]["metrics"]["invalid_or_hard"]["holm_m2_adjusted_p"] = p
        res["contrasts"][cid]["metrics"]["invalid_or_hard"]["survives_alpha_0.05"] = p < 0.05
    for cid, blob in res["contrasts"].items():
        if blob["kind"] == "exploratory":
            blob["multiple_comparison_note"] = "探索性；未做确认性校正，不得写成新的显著结论"

    # 交互趋势（G×I）：仅描述
    def rate(arm, metric="invalid_or_hard"):
        sub = [by_case_arm[(c, arm)] for c in cases if (c, arm) in by_case_arm]
        return sum(flag(r, metric) for r in sub) / max(1, len(sub))

    try:
        res["interaction_descriptive"] = {
            "metric": "invalid_or_hard",
            "G_effect_without_I_pp": round((rate("G1I0") - rate("G0I0")) * 100, 2),
            "G_effect_with_I_pp": round((rate("G1I1") - rate("G0I1")) * 100, 2),
            "I_effect_without_G_pp": round((rate("G0I1") - rate("G0I0")) * 100, 2),
            "I_effect_with_G_pp": round((rate("G1I1") - rate("G1I0")) * 100, 2),
            "note": "仅描述差异方向；本样本量不足以做确认性交互检验",
        }
    except KeyError:
        res["interaction_descriptive"] = {"note": "四臂不全，无法计算"}

    keys = ["case_uid", "arm"] + [f"{p}_{m}" for p in ("pre", "post")
                                  for m in ("hard", "p2", "p4")] + \
           ["patch_events", "n_fields_changed", "route", "parse_status", "latency_ms"]
    with open(out / "case_level.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(keys)
        for r in sorted(rows, key=lambda z: (z["case_uid"], z["arm"])):
            pre = r.get("pre") or {}
            post = r.get("post") or {}
            w.writerow([r["case_uid"], r["arm"],
                        pre.get("has_hard"), pre.get("p2"), pre.get("p4"),
                        post.get("has_hard"), post.get("p2"), post.get("p4"),
                        r.get("patch_events"), r.get("n_fields_changed"),
                        r.get("route"), r.get("parse_status"), r.get("latency_ms")])

    (out / "paired_tests.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
    print(json.dumps({"n_rows": res["n_rows"], "n_cases": res["n_cases"],
                      "missing": len(missing), "dryrun": res["dryrun_contaminated"],
                      "per_arm": {k: v["invalid_or_hard"] for k, v in res["per_arm"].items()},
                      "H_G_p": res["contrasts"].get("H_G", {}).get("metrics", {})
                      .get("invalid_or_hard", {}).get("mcnemar_exact_two_sided_p"),
                      "H_I_p": res["contrasts"].get("H_I", {}).get("metrics", {})
                      .get("invalid_or_hard", {}).get("mcnemar_exact_two_sided_p")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(__import__("sys").argv[1:]))
