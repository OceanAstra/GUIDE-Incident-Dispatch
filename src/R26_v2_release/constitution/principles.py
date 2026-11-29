"""
Constitution 业务原则 - P1-P7 验证（LLM Self-Critique 版本）

核心设计：
- 优先使用 LLM Self-Critique 判断（llm_judge.py）
- LLM 不可用时降级到规则版本（rules_fallback.py）
- P1-P6 原始原则 + P7 反例过滤（代码自加创新）

P4: 能力匹配（真实检查 fault_coverage）
P6: 历史经验（检查 recall_source）
P7: 反例过滤（结构化条件求值）
"""
import json
from pathlib import Path
from typing import Optional

from .llm_judge import judge_all_principles
from .rules_fallback import verify_rules_only

KB_DIR = Path("/root/autodl-tmp/nie-agent-work/KB")


def _load_kb(filename: str) -> dict:
    with open(KB_DIR / filename, "r", encoding="utf-8") as f:
        return json.load(f)


# ── P4: 能力匹配 ──────────────────────────────
def _check_P4(dispatch, fault) -> dict:
    """
    检查派出岗位的 fault_coverage 是否覆盖当前故障类型。

    只检查 primary（主责）的 fault_coverage，
    support（辅责）的 coverage 由现场情况决定，不过度约束。
    与 rules_fallback.py _check_P4_rules 保持一致。
    """
    issues = []
    fault_type = fault.get("type", "")
    primary = dispatch.get("primary", "")

    if not fault_type or not primary:
        return {"passed": True, "issues": []}

    kb = _load_kb("occupations_kb.json")
    occ_map = {o["id"]: o for o in kb["occupations"]}

    occ = occ_map.get(primary, {})
    coverage = occ.get("fault_coverage", [])
    if fault_type not in coverage:
        issues.append(
            f"主岗 {primary}({occ.get('title_cn','')}) 的 fault_coverage "
            f"不包含 {fault_type}，当前覆盖: {', '.join(coverage) or '无'}"
        )

    return {"passed": len(issues) == 0, "issues": issues}


# ── P6: 历史经验 ──────────────────────────────
def _check_P6(dispatch, fault) -> dict:
    """检查是否参考了历史经验（新工单应该有较高不确定性）"""
    issues = []
    recall_source = dispatch.get("recall_source", "new")
    confidence = dispatch.get("confidence", 1.0)

    # 新工单（无历史）且高置信 → 警示
    if recall_source == "new" and confidence > 0.9:
        issues.append(
            f"新工单（无历史）但置信度极高({confidence:.0%})，"
            f"建议降低置信度或要求复核"
        )

    # 从记忆回写的采纳率
    recall_records = dispatch.get("recall_records", [])
    if recall_records:
        adopt_rate = sum(
            1 for r in recall_records
            if r.get("outcome", {}).get("status") == "采纳"
        ) / len(recall_records)
        if adopt_rate < 0.6:
            issues.append(
                f"同类故障历史采纳率仅{adopt_rate:.0%}，"
                f"当前方案与历史经验不一致，请复核"
            )

    return {"passed": len(issues) == 0, "issues": issues}


# ── P7: 反例过滤 ──────────────────────────────
def _evaluate_conditions(conditions: dict, fault: dict) -> bool:
    """
    求值结构化反例条件是否命中。
    conditions: {
        "min_severity": int,
        "max_severity": int,
        "severity_eq": int,
        "fault_type_not": [str],
        "mechanism_in": [str],
        "mechanism_not": [str],
        "pressure_ratio_gte": float,
        "component_not": [str],
        "component_type_in": [str],
    }
    空 dict {} 表示 any（全匹配），返回 True。
    """
    if not conditions:
        return True  # any

    severity = fault.get("severity", 0)
    pressure_ratio = fault.get("pressure_ratio", 0)
    mechanism = fault.get("mechanism", "")
    fault_type = fault.get("type", "")
    component_type = fault.get("component_type", "")

    # min_severity
    if "min_severity" in conditions and not (severity >= conditions["min_severity"]):
        return False
    # max_severity
    if "max_severity" in conditions and not (severity <= conditions["max_severity"]):
        return False
    # severity_eq
    if "severity_eq" in conditions and severity != conditions["severity_eq"]:
        return False
    # Bug修复4: 支持 plain severity 字段
    if "severity" in conditions and severity != conditions["severity"]:
        return False
    # fault_type_not
    if "fault_type_not" in conditions and fault_type in conditions["fault_type_not"]:
        return False
    # mechanism_in
    if "mechanism_in" in conditions and mechanism not in conditions["mechanism_in"]:
        return False
    # mechanism_not
    if "mechanism_not" in conditions and mechanism in conditions["mechanism_not"]:
        return False
    # pressure_ratio_gte
    if "pressure_ratio_gte" in conditions and not (pressure_ratio >= conditions["pressure_ratio_gte"]):
        return False
    # component_type_in
    if "component_type_in" in conditions and component_type not in conditions["component_type_in"]:
        return False

    return True


def _check_P7(dispatch, fault) -> dict:
    """检查派出岗位是否有针对当前故障的反例记录（结构化条件求值）"""
    issues = []
    fault_type = fault.get("type", "")
    primary = dispatch.get("primary", "")
    support = dispatch.get("support", [])
    all_occs = [primary] + [o for o in support if o]

    if not fault_type or not all_occs:
        return {"passed": True, "issues": []}

    kb = _load_kb("counterexamples.json")
    ce_list = kb.get("counterexamples", [])

    for occ_id in all_occs:
        for ce in ce_list:
            if ce.get("occ_id") != occ_id:
                continue
            if ce.get("fault_type") and ce.get("fault_type") != fault_type:
                continue
            conditions = ce.get("conditions", {})
            if _evaluate_conditions(conditions, fault):
                raw = ce.get("_raw_scenario", str(conditions))
                issues.append(
                    f"岗位 {occ_id} 在当前故障条件下有反例记录："
                    f"条件={raw}，原因={ce.get('rejection_reason','')}"
                )

    return {"passed": len(issues) == 0, "issues": issues}


# ── 原有 P1/P2/P3/P5 ────────────────────────
def _check_P1(dispatch, fault) -> dict:
    pressure_ratio = fault.get("pressure_ratio", 0)
    issues = []
    if pressure_ratio >= 0.85:
        if "OCC_001" not in (dispatch.get("support", []) + [dispatch.get("primary", "")]):
            issues.append("高压运行(pressure_ratio≥0.85)但未追加阴极保护工程师(OCC_001)")
    if fault.get("has_ffs_trigger"):
        if "OCC_014" not in (dispatch.get("support", []) + [dispatch.get("primary", "")]):
            issues.append("FFS触发但未追加应力分析工程师(OCC_014)")
    # 焊接修复必加试压
    has_welding = any(
        o in (dispatch.get("support", []) + [dispatch.get("primary", "")])
        for o in ["OCC_008", "OCC_009"]
    )
    if has_welding:
        if "OCC_037" not in (dispatch.get("support", []) + [dispatch.get("primary", "")]):
            issues.append("焊接工程师已派出但未追加试压工程师(OCC_037)")
    return {"passed": len(issues) == 0, "issues": issues}


def _check_P2(dispatch, fault) -> dict:
    severity = fault.get("severity", 0)
    issues = []
    if severity >= 4:
        if dispatch.get("escalation") not in ["需要升级"]:
            issues.append(f"严重故障(severity={severity})未标注升级")
        if severity == 5:
            for occ in ["OCC_029", "OCC_030"]:
                if occ not in (dispatch.get("support", []) + [dispatch.get("primary", [])]):
                    issues.append(f"危急(severity=5)故障未派出{occ}")
    return {"passed": len(issues) == 0, "issues": issues}


def _check_P3(dispatch, fault) -> dict:
    issues = []
    if not dispatch.get("primary") and not dispatch.get("support"):
        issues.append("派工方案无任何岗位")
    return {"passed": len(issues) == 0, "issues": issues}


def _check_P5(dispatch, fault) -> dict:
    severity = fault.get("severity", 0)
    issues = []
    if severity >= 4:
        crew = dispatch.get("crew", "")
        # CREW_EMERGENCY* 任一变体均算应急班组
        if not crew.startswith("CREW_EMERGENCY"):
            issues.append(f"严重故障(severity={severity})未派应急班组(CREW_EMERGENCY*)")
    return {"passed": len(issues) == 0, "issues": issues}


PRINCIPLES = {
    "P1": {"name": "工艺安全",   "rule": "禁带压→阴极保护；FFS必出；焊接→试压"},
    "P2": {"name": "应急响应",   "rule": "severity≥4标注升级；severity=5→OCC_029+OCC_030"},
    "P3": {"name": "资质合规",   "rule": "派工方案不能为空"},
    "P4": {"name": "能力匹配",   "rule": "主岗 fault_coverage 必须覆盖当前故障类型"},
    "P5": {"name": "优先级",     "rule": "severity≥4→CREW_EMERGENCY"},
    "P6": {"name": "历史经验",   "rule": "新工单高置信需警示；历史采纳率低需复核"},
    "P7": {"name": "反例合规",   "rule": "派出岗位在同类故障有反例记录需标注"},
}


def verify(dispatch: dict, fault: dict,
           force_rules: bool = False) -> dict:
    """
    运行全部 P1-P7 验证。

    策略：
    1. 优先使用 LLM Self-Critique 判断（llm_judge.py）
    2. LLM 不可用或失败时，降级到规则版本（rules_fallback.py）

    Args:
        dispatch: 派工方案
        fault: 故障工单
        force_rules: True 时强制使用规则版本（用于对比实验）

    Returns: {"overall": "PASS"|"FAIL", "failed": [P1,...], "details": {...},
              "mode": "llm"|"rules"}
    """
    # 强制规则模式（用于 ablation 对照）
    if force_rules:
        result = verify_rules_only(dispatch, fault)
        result["mode"] = "rules"
        return result

    # 优先 LLM Self-Critique
    llm_result = judge_all_principles(dispatch, fault)

    if llm_result is not None:
        # LLM 判断成功，补充 P7（反例过滤，规则判断）
        from .rules_fallback import _check_P7_rules
        p7_result = _check_P7_rules(dispatch, fault)
        llm_result["details"]["P7"] = {
            "name": PRINCIPLES["P7"]["name"],
            **p7_result,
        }
        if p7_result.get("verdict") == "FAIL":
            llm_result["failed"].append("P7")
            llm_result["overall"] = "FAIL"

        # P1/P2 强制用 rules 结果：先清掉 LLM 的结果，避免重复条目
        llm_result["failed"] = [f for f in llm_result["failed"] if f not in ("P1", "P2")]

        # P1 强制用 rules 结果（P1 条件判断客观，LLM 随机波动大）
        p1_rules = _check_P1(dispatch, fault)
        llm_result["details"]["P1"] = {
            "name": PRINCIPLES["P1"]["name"],
            "verdict": "PASS" if p1_rules["passed"] else "FAIL",
            "reasoning": p1_rules["issues"][0] if p1_rules["issues"] else "工艺安全检查通过",
            "violations": p1_rules["issues"],
        }
        if not p1_rules["passed"]:
            llm_result["failed"].append("P1")
            llm_result["overall"] = "FAIL"
        else:
            llm_result["failed"] = [f for f in llm_result["failed"] if f != "P1"]

        # P2 强制用 rules 结果（升级标注是客观字段，LLM 推理容易误判）
        p2_rules = _check_P2(dispatch, fault)
        llm_result["details"]["P2"] = {
            "name": PRINCIPLES["P2"]["name"],
            "verdict": "PASS" if p2_rules["passed"] else "FAIL",
            "reasoning": p2_rules["issues"][0] if p2_rules["issues"] else "应急响应检查通过",
            "violations": p2_rules["issues"],
        }
        if not p2_rules["passed"]:
            llm_result["failed"].append("P2")
            llm_result["overall"] = "FAIL"
        else:
            llm_result["failed"] = [f for f in llm_result["failed"] if f != "P2"]

        # P4 强制用 rules 结果（KB 数据匹配是客观检查，LLM 推理容易误判）
        p4_rules = _check_P4(dispatch, fault)
        llm_result["details"]["P4"] = {
            "name": PRINCIPLES["P4"]["name"],
            "verdict": "PASS" if p4_rules["passed"] else "FAIL",
            "reasoning": p4_rules["issues"][0] if p4_rules["issues"] else "主岗 fault_coverage 覆盖当前故障类型",
            "violations": p4_rules["issues"],
        }
        if not p4_rules["passed"]:
            llm_result["failed"].append("P4")
            llm_result["overall"] = "FAIL"
        else:
            llm_result["failed"] = [f for f in llm_result["failed"] if f != "P4"]

        # P3 强制用 rules 结果（P3 客观：primary 非空且 OCC ID 有效）
        p3_rules = _check_P3(dispatch, fault)
        llm_result["details"]["P3"] = {
            "name": PRINCIPLES["P3"]["name"],
            "verdict": "PASS" if p3_rules["passed"] else "FAIL",
            "reasoning": p3_rules["issues"][0] if p3_rules["issues"] else "资质合规检查通过",
            "violations": p3_rules["issues"],
        }
        if not p3_rules["passed"]:
            llm_result["failed"].append("P3")
            llm_result["overall"] = "FAIL"
        else:
            llm_result["failed"] = [f for f in llm_result["failed"] if f != "P3"]

        # P5 强制用 rules 结果（P5 客观：severity>=4 → CREW_EMERGENCY*）
        p5_rules = _check_P5(dispatch, fault)
        llm_result["details"]["P5"] = {
            "name": PRINCIPLES["P5"]["name"],
            "verdict": "PASS" if p5_rules["passed"] else "FAIL",
            "reasoning": p5_rules["issues"][0] if p5_rules["issues"] else "优先级检查通过",
            "violations": p5_rules["issues"],
        }
        if not p5_rules["passed"]:
            llm_result["failed"].append("P5")
            llm_result["overall"] = "FAIL"
        else:
            llm_result["failed"] = [f for f in llm_result["failed"] if f != "P5"]

        # P6 仅判断历史经验语义（与 execution health 解耦）
        # P6 是 review signal（WARN），不是 repairable hard violation
        # P6 不进入 failed 列表，不触发 replan
        p6_rules = _check_P6(dispatch, fault)
        p6_verdict = "PASS" if p6_rules["passed"] else "WARN"  # WARN not FAIL
        p6_reasoning = p6_rules["issues"][0] if p6_rules["issues"] else "历史参考通过"
        llm_result["details"]["P6"] = {
            "name": PRINCIPLES["P6"]["name"],
            "verdict": p6_verdict,
            "reasoning": p6_reasoning,
            "violations": p6_rules["issues"],
        }

        # review_flags: 包含需要复核的 signal（P6 WARN 等）
        review_flags = []
        if p6_verdict == "WARN":
            review_flags.append("P6")

        llm_result["mode"] = "llm+rules_P1_P2_P3_P4_P5_P6"
        llm_result["review_flags"] = sorted(review_flags)
        llm_result["requires_review"] = bool(review_flags)

        # ── 最终 failed 唯一重建（不包含 P6）────────────────
        # P6 是 review signal，不是 repairable hard violation
        all_pids = ["P1", "P2", "P3", "P4", "P5", "P7"]  # P6 excluded from failed
        llm_result["failed"] = sorted(set(
            pid for pid in all_pids
            if llm_result["details"].get(pid, {}).get("verdict") == "FAIL"
        ))
        llm_result["overall"] = "PASS" if not llm_result["failed"] else "FAIL"

        return llm_result

    # LLM 不可用，降级到规则版本
    result = verify_rules_only(dispatch, fault)
    result["mode"] = "rules"
    return result


def stability_check(dispatch_history: list) -> dict:
    if len(dispatch_history) < 2:
        return {"stable": True}
    d1, d2 = dispatch_history[-2], dispatch_history[-1]
    if d1.get("primary") != d2.get("primary"):
        return {"stable": False, "reason": "连续2单主岗不一致"}
    return {"stable": True}
