#!/usr/bin/env python3
"""measure_latency_and_router.py — RQ3 的两项**离线**工作（零模型调用）

Part A · 确定性后处理延迟
    对 RQ1 归档的 60 份**已生成**原始候选，重复跑
        PRE verify → GuardPipeline.apply → POST verify
    分离 warmup 与 measured samples，报 p50 / p95 / mean / sd、样本数、环境、测量方式。
    ⚠️ 只测"确定性后处理"，**不等于端到端耗时**；不得与生成延迟相减当"占比"。

Part B · Router 五分支构造测试
    用**人工构造**的 fault / candidate 输入，逐个触发 router.py 的五个分支。
    ⚠️ 全部是构造输入；真实 PHMSA 语料 60/60 只走 REVIEW。
    本脚本**不修改**冻结源码、不编造 pressure_ratio。

用法
----
    python3 -I measure_latency_and_router.py --cases-root <RQ1/05_原始模型输出> \
        --out-latency 04_RQ3/latency_trials.csv --out-stats 04_RQ3/latency_stats.json \
        --out-router 04_RQ3/router_synthetic_cases.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import importlib.util as _a2_importlib
_a2_spec = _a2_importlib.spec_from_file_location("a2_local_bootstrap", Path(__file__).resolve().parent / "a2_bootstrap.py")
_a2_boot = _a2_importlib.module_from_spec(_a2_spec)
_a2_spec.loader.exec_module(_a2_boot)
_a2_boot.load()
PKG_ROOT = _a2_boot.PKG_ROOT

from vnext_source.contracts import CandidateDispatch, ExecutionStatus  # noqa: E402
from vnext_source.verification_adapter import verify_deterministic  # noqa: E402
from vnext_source.guard_pipeline import GuardPipeline  # noqa: E402
from vnext_source.router import route_from_guarded  # noqa: E402

WARMUP = 5
REPEATS = 20


def load_case(d: Path) -> tuple[dict, dict, dict | None]:
    raw = json.loads((d / "raw_candidate.json").read_text(encoding="utf-8"))
    fd = raw.get("final_dispatch") or raw
    src = json.loads((d / "source_input.json").read_text(encoding="utf-8"))
    prov = None
    p = d / "provenance.json"
    if p.is_file():
        prov = json.loads(p.read_text(encoding="utf-8"))
    return fd, src, prov


def to_cand(fd: dict) -> CandidateDispatch:
    return CandidateDispatch(
        primary=fd["primary"], support=tuple(fd.get("support") or ()),
        crew=fd.get("crew", ""), engineer=fd.get("engineer", ""),
        escalation=fd.get("escalation", ""), actions=tuple(fd.get("actions") or ()),
        confidence=float(fd.get("confidence", 0)))


def part_a(cases_root: Path) -> tuple[list[dict], dict]:
    guard = GuardPipeline()
    cases = sorted(p for p in cases_root.iterdir() if p.is_dir())
    trials = []
    for warm in range(WARMUP):  # 预热：不记录
        fd, src, prov = load_case(cases[warm % len(cases)])
        c = to_cand(fd)
        verify_deterministic(c, src, None, prov)
        g = guard.apply(c, src)
        verify_deterministic(g.candidate, src, None, prov)

    for rep in range(REPEATS):
        for d in cases:
            fd, src, prov = load_case(d)
            c = to_cand(fd)

            t0 = time.perf_counter()
            verify_deterministic(c, src, None, prov)
            t1 = time.perf_counter()
            g = guard.apply(c, src)
            t2 = time.perf_counter()
            verify_deterministic(g.candidate, src, None, prov)
            t3 = time.perf_counter()

            trials.append({
                "case_uid": d.name, "repeat": rep,
                "verify_pre_us": round((t1 - t0) * 1e6, 2),
                "guard_us": round((t2 - t1) * 1e6, 2),
                "verify_post_us": round((t3 - t2) * 1e6, 2),
                "total_us": round((t3 - t0) * 1e6, 2),
                "n_patches": len(g.patches),
            })

    def pct(xs, p):
        xs = sorted(xs)
        if not xs:
            return None
        z = (len(xs) - 1) * p
        lo, hi = int(z), min(int(z) + 1, len(xs) - 1)
        return round(xs[lo] + (xs[hi] - xs[lo]) * (z - lo), 2)

    tot = [t["total_us"] for t in trials]
    stats = {
        "schema": "A2-RQ3-LATENCY-1",
        "what": "确定性后处理：verify_deterministic(PRE) + GuardPipeline.apply + verify_deterministic(POST)",
        "unit": "microseconds",
        "n_cases": len(cases), "repeats": REPEATS, "warmup_passes": WARMUP,
        "n_measured_samples": len(tot),
        "method": "time.perf_counter()，单进程、单线程、连续测量；未做 CPU 亲和性绑定",
        "environment": {
            "python": platform.python_version(), "platform": platform.platform(),
            "machine": platform.machine(), "processor": platform.processor() or "unknown",
            "cpu_count": os.cpu_count(),
        },
        "total_us": {
            "mean": round(statistics.fmean(tot), 2),
            "median": round(statistics.median(tot), 2),
            "p50": pct(tot, 0.50), "p95": pct(tot, 0.95),
            "min": min(tot), "max": max(tot),
            "sd": round(statistics.pstdev(tot), 2),
        },
        "component_us": {
            k: {"p50": pct([t[f"{k}_us"] for t in trials], 0.50),
                "p95": pct([t[f"{k}_us"] for t in trials], 0.95),
                "mean": round(statistics.fmean([t[f"{k}_us"] for t in trials]), 2)}
            for k in ("verify_pre", "guard", "verify_post")
        },
        "comparison_to_generation_latency": {
            "generation_mean_ms_RQ1": 2532.28,
            "generation_median_ms_RQ1": 1987.50,
            "generation_p90_ms_RQ1": 4789.07,
            "generation_source": "RQ1 归档 60 份 generation_result.json（不同时间/不同环境测得）",
            "warning": ("两组数字来自不同环境与不同时间，**不得相减当占比**。"
                        "只能分别报告：生成延迟的量级与确定性后处理的量级相差约三个数量级。"),
        },
        "limits": [
            "只测确定性后处理，不含网络/生成/磁盘 I/O",
            "未做 CPU 亲和性绑定与频率锁定，绝对值会随机器负载波动",
            "相对量级（后处理 ≪ 生成）是稳健的；绝对微秒数不跨机器可比",
        ],
    }
    return trials, stats


# ── Part B：Router 五分支构造测试 ─────────────────────────────────────────────
def base_fault(**kw) -> dict:
    f = {"case_uid": "SYNTHETIC::router::case", "type": "FAULT_LEAK", "severity": 3,
         "mechanism": "第三方破坏", "commodity": "NATURAL GAS", "description": "synthetic"}
    f.update(kw)
    return f


def mk_cand(**kw) -> CandidateDispatch:
    d = {"primary": "OCC_033", "support": ("OCC_029",), "crew": "CREW_EMERGENCY",
         "engineer": "", "escalation": "REQUIRED",
         "actions": ("隔离泄漏管段",), "confidence": 0.8}
    d.update(kw)
    return CandidateDispatch(primary=d["primary"], support=tuple(d["support"]),
                             crew=d["crew"], engineer=d["engineer"],
                             escalation=d["escalation"], actions=tuple(d["actions"]),
                             confidence=float(d["confidence"]))


def part_b() -> list[dict]:
    from vnext_source.ontology_integrity import OntologyIntegrityValidator

    validator = OntologyIntegrityValidator()
    prov_withmissing = {f: {"provenance": "MISSING_UNKNOWN"}
                        for f in ("pressure_ratio", "has_ffs_trigger", "pipe_age",
                                  "cp_status", "coated_status")}
    st = ExecutionStatus(converged=True, stop_reason="FINAL", fallback_reason="",
                         iteration_count=1, latency_ms=0.0)

    rows = []

    def run(label, cand, fault, prov, expect, why, integrity=False):
        gp = GuardPipeline(integrity_result=validator.validate(cand)) if integrity else GuardPipeline()
        g = gp.apply(cand, fault)
        post = verify_deterministic(g.candidate, fault, None, prov)
        r = route_from_guarded(g, st, post)
        rows.append({"id": label, "constructed": True, "why": why,
                     "expected_route": expect, "actual_route": r.route,
                     "match": r.route == expect, "route_reason": r.reason[:200],
                     "guard_error_codes": [e.code for e in g.errors],
                     "post_hard": len(post.hard_violations),
                     "post_flags": list(post.review_flags),
                     "integrity_validator_wired": integrity})

    # 1) REVIEW —— 真实语料的那种：缺 pressure_ratio ⇒ P1/P7 NOT_EVALUABLE
    run("R-REVIEW", mk_cand(), base_fault(severity=4), prov_withmissing,
        "REVIEW", "缺 pressure_ratio ⇒ P1/P7 NOT_EVALUABLE ⇒ review_flags 非空")

    # 2) ACCEPT —— 参数齐全、无 review flag、无 hard、无 guard error
    prov_full = {f: {"provenance": "SOURCE_OBSERVED"}
                 for f in ("pressure_ratio", "has_ffs_trigger", "pipe_age",
                           "cp_status", "coated_status")}
    run("R-ACCEPT",
        mk_cand(primary="OCC_033", support=("OCC_029", "OCC_030"), escalation="REQUIRED"),
        base_fault(severity=4, pressure_ratio=0.5), prov_full,
        "ACCEPT", "参数齐全、无硬违规、无 review flag")

    # 3) TARGETED_REPLAN —— 残留硬违规，且 **Guard 修不了**：
    #    P4（主岗 fault_coverage 不含故障类型）不在 Guard 的任何 patch 规则里。
    #    实测：OCC_003 的 coverage = {FAULT_LEAK, FAULT_HIT}，遇 FAULT_RUPTURE ⇒ P4 FAIL，Guard 无 patch。
    run("R-REPLAN",
        mk_cand(primary="OCC_003", support=("OCC_029", "OCC_030"), crew="CREW_EMERGENCY"),
        {"case_uid": "SYNTHETIC::router::replan", "type": "FAULT_RUPTURE", "severity": 3,
         "mechanism": "其他", "commodity": "NATURAL GAS", "description": "synthetic"},
        prov_withmissing,
        "TARGETED_REPLAN", "P4：主岗 OCC_003 的 fault_coverage 不含 FAULT_RUPTURE，Guard 不修 P4")

    # 4) ESCALATE —— 致命 guard error（MALFORMED_ESCALATION）
    run("R-ESCALATE", mk_cand(escalation="URGENT"),
        base_fault(severity=4), prov_withmissing,
        "ESCALATE", "escalation=URGENT 非法 ⇒ 归一化阶段产出 MALFORMED_ESCALATION 致命错误")

    # 5) EXECUTION_RECOVERY —— ontology 完整性错误（非法 OCC ID）
    #    必须把 OntologyIntegrityValidator 的结果接进 GuardPipeline，
    #    否则该分支在本构造下不可达（这本身是一条应当记录的接口事实）。
    run("R-RECOVERY", mk_cand(primary="OCC_999"),
        base_fault(severity=3), prov_withmissing,
        "EXECUTION_RECOVERY", "primary=OCC_999 非法 ⇒ INVALID_OCCUPATION_ID（非致命）",
        integrity=True)

    return rows


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases-root", default=str(PKG_ROOT / "data" / "evaluation" / "RQ1_60cases"))
    ap.add_argument("--out-latency", default=str(PKG_ROOT / "_generated" / "RQ3" / "latency_trials.csv"))
    ap.add_argument("--out-stats", default=str(PKG_ROOT / "_generated" / "RQ3" / "latency_stats.json"))
    ap.add_argument("--out-router", default=str(PKG_ROOT / "_generated" / "RQ3" / "router_synthetic_cases.jsonl"))
    a = ap.parse_args(argv)

    trials, stats = part_a(Path(a.cases_root))
    for p in (a.out_latency, a.out_stats, a.out_router):
        Path(p).parent.mkdir(parents=True, exist_ok=True)

    keys = list(trials[0])
    with open(a.out_latency, "w", encoding="utf-8", newline="") as f:
        f.write(",".join(keys) + "\n")
        for t in trials:
            f.write(",".join(str(t[k]) for k in keys) + "\n")
    Path(a.out_stats).write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    router_rows = part_b()
    with open(a.out_router, "w", encoding="utf-8") as f:
        for r in router_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(json.dumps({
        "latency_samples": len(trials),
        "latency_total_p50_us": stats["total_us"]["p50"],
        "latency_total_p95_us": stats["total_us"]["p95"],
        "router_branches": {r["id"]: f"{r['actual_route']} ({'MATCH' if r['match'] else 'MISMATCH'})"
                            for r in router_rows},
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
