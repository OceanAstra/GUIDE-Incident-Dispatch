#!/usr/bin/env python3
"""replay_guard.py — 对任意候选做「PRE 验证 → Guard → POST 验证 → Router」的**确定性**重放。

这个脚本是本轮 RQ2 的"另一条腿"：无论候选来自真实模型还是 dry-run，都走**同一个**函数，
因此四臂的 Guard 前后对照是严格配对的（同一候选、同一 verifier、同一 KB 快照）。

它不调用任何模型、不写任何冻结文件、不改任何业务规则。

用法
----
    python3 -I replay_guard.py --runs <all_runs.jsonl> --out <runs_with_guard.jsonl>
"""
from __future__ import annotations

import argparse
import json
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
from vnext_source.router import route_from_guarded  # noqa: E402
from vnext_source.contracts import ExecutionStatus  # noqa: E402

FIELDS = ("primary", "support", "crew", "engineer", "escalation", "actions", "confidence")


def to_candidate(fd: dict) -> CandidateDispatch:
    return CandidateDispatch(
        primary=fd["primary"],
        support=tuple(fd.get("support") or ()),
        crew=fd.get("crew", ""),
        engineer=fd.get("engineer", ""),
        escalation=fd.get("escalation", ""),
        actions=tuple(fd.get("actions") or ()),
        confidence=float(fd.get("confidence", 0)),
    )


def sig(v) -> dict:
    """把 VerificationResult 压成可序列化的信号集。"""
    hard = list(getattr(v, "hard_violations", ()) or ())
    flags = list(getattr(v, "review_flags", ()) or ())
    det = getattr(v, "details", {}) or {}
    return {
        "overall": getattr(v, "overall", None),
        "hard_violations": hard,
        "n_hard": len(hard),
        "has_hard": bool(hard),
        "p2": bool(any(h.startswith("P2") for h in hard)),
        "p4": bool(any(h.startswith("P4") for h in hard)),
        "p5": bool(any(h.startswith("P5") for h in hard)),
        "review_flags": flags,
        "p1_not_evaluable": "P1:NOT_EVALUABLE" in flags,
        "p6_warn": "P6" in flags,
        "p7_not_evaluable": "P7:NOT_EVALUABLE" in flags,
        "details": {k: det.get(k) for k in ("P1", "P2", "P3", "P4", "P5", "P6", "P7")},
    }


def replay_one(cand_dict: dict, fault: dict, prov: dict | None) -> dict:
    """PRE → Guard → POST → Route，全部走冻结实现。"""
    guard = GuardPipeline()
    try:
        cand = to_candidate(cand_dict)
    except Exception as e:  # noqa: BLE001
        return {"replay_error": f"{type(e).__name__}: {e}"}

    pre = verify_deterministic(cand, fault, None, prov)
    guarded = guard.apply(cand, fault)
    post = verify_deterministic(guarded.candidate, fault, None, prov)
    route = route_from_guarded(guarded, ExecutionStatus(
        converged=True, stop_reason="FINAL", fallback_reason="", iteration_count=1, latency_ms=0.0), post)

    g_fields = {
        "primary": guarded.candidate.primary,
        "support": list(guarded.candidate.support),
        "crew": guarded.candidate.crew,
        "engineer": guarded.candidate.engineer,
        "escalation": guarded.candidate.escalation,
        "actions": list(guarded.candidate.actions),
        "confidence": guarded.candidate.confidence,
    }
    patches = [{
        "rule_id": getattr(p, "rule_id", None),
        "field": getattr(p, "field", None),
        "old_value": getattr(p, "old_value", None),
        "new_value": getattr(p, "new_value", None),
        "source": getattr(p, "source", None),
    } for p in guarded.patches]
    changed = [f for f in FIELDS if cand_dict.get(f) != g_fields.get(f)]

    return {
        "pre": sig(pre),
        "post": sig(post),
        "patch_events": len(patches),
        "patches": patches,
        "guarded_fields_changed": changed,
        "n_fields_changed": len(changed),
        "route": route.route,
        "route_reason": route.reason,
        "guard_errors": [{"code": getattr(e, "code", None), "reason": getattr(e, "reason", None)}
                         for e in guarded.errors],
        "guarded_candidate": g_fields,
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    rows = [json.loads(x) for x in Path(a.runs).read_text(encoding="utf-8").splitlines() if x.strip()]
    out, n_err = [], 0
    for r in rows:
        if r.get("parse_status") != "success" or not r.get("candidate"):
            # ITT：解析失败的行保留，PRE/POST 全部记为空且标记 invalid
            r2 = dict(r)
            r2.update({"pre": None, "post": None, "patch_events": 0, "patches": [],
                       "guarded_fields_changed": [], "n_fields_changed": 0,
                       "route": "INVALID_OUTPUT", "route_reason": "no schema-valid candidate",
                       "guard_errors": [], "guarded_candidate": None,
                       "replay_note": "ITT: kept as failure, not silently dropped"})
            out.append(r2)
            continue
        res = replay_one(r["candidate"], r["fault"], r.get("provenance"))
        if "replay_error" in res:
            n_err += 1
        r2 = dict(r)
        r2.update(res)
        out.append(r2)

    dest = Path(a.out)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w", encoding="utf-8") as f:
        for x in out:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(json.dumps({"n_in": len(rows), "n_out": len(out), "replay_errors": n_err},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
