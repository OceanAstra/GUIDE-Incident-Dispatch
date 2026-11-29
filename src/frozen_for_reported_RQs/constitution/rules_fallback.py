"""
Constitution AI - 规则降级版本
当 LLM 不可用时，用规则函数做判断
保留原始 principles.py 的判断逻辑
"""
from pathlib import Path
import json

KB_DIR = Path("/root/autodl-tmp/nie-agent-work/KB")

# ── P4: 能力匹配（需要 KB 数据）─────────────────────────────
def _load_occupations_kb():
    with open(KB_DIR / "occupations_kb.json", "r", encoding="utf-8") as f:
        return json.load(f)


def _check_P4_rules(dispatch, fault) -> dict:
    """
    检查派出岗位的 fault_coverage 是否覆盖当前故障类型。

    只检查 primary（主责）的 fault_coverage，support（辅责）的 coverage 由现场情况决定，
    不过度约束（符合工业实践中 support 阵容动态调整的特点）。
    """
    issues = []
    fault_type = fault.get("type", "")
    primary = dispatch.get("primary", "")

    if not fault_type or not primary:
        return {"verdict": "PASS", "reasoning": "无岗位或无故障类型，跳过", "violations": []}

    kb = _load_occupations_kb()
    occ_map = {o["id"]: o for o in kb["occupations"]}

    occ = occ_map.get(primary, {})
    coverage = occ.get("fault_coverage", [])
    if fault_type not in coverage:
        issues.append(
            f"主岗 {primary}({occ.get('title_cn','')}) 的 fault_coverage "
            f"不包含 {fault_type}，当前覆盖: {', '.join(coverage) or '无'}"
        )

    if issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(issues), "violations": issues}
    return {"verdict": "PASS", "reasoning": "主岗 fault_coverage 覆盖当前故障类型", "violations": []}


# ── P6: 历史经验 ──────────────────────────────────────
def _check_P6_rules(dispatch, fault) -> dict:
    """检查历史经验一致性"""
    issues = []
    recall_source = dispatch.get("recall_source", "new")
    confidence = dispatch.get("confidence", 1.0)

    if recall_source == "new" and confidence > 0.9:
        issues.append(
            f"新工单（无历史）但置信度极高({confidence:.0%})，"
            f"建议降低置信度或要求复核"
        )

    recall_records = dispatch.get("recall_records", [])
    if recall_records:
        adopt_rate = sum(
            1 for r in recall_records
            if r.get("outcome", {}).get("status") == "采纳"
        ) / len(recall_records)
        if adopt_rate < 0.6:
            issues.append(
                f"同类故障历史采纳率仅{adopt_rate:.0%}，"
                f"当前方案与历史经验不一致"
            )

    if issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(issues), "violations": issues}
    return {"verdict": "PASS", "reasoning": "历史经验检查通过", "violations": []}


# ── P7 反例过滤（规则版本）─────────────────────────────
def _evaluate_conditions(conditions: dict, fault: dict) -> bool:
    """求值结构化反例条件是否命中"""
    if not conditions:
        return True

    severity = fault.get("severity", 0)
    pressure_ratio = fault.get("pressure_ratio", 0)
    mechanism = fault.get("mechanism", "")
    fault_type = fault.get("type", "")
    component_type = fault.get("component_type", "")

    if "min_severity" in conditions and not (severity >= conditions["min_severity"]):
        return False
    if "max_severity" in conditions and not (severity <= conditions["max_severity"]):
        return False
    if "severity_eq" in conditions and severity != conditions["severity_eq"]:
        return False
    # Bug修复1: 支持 plain severity 字段（35+条B级数据使用此字段）
    if "severity" in conditions and severity != conditions["severity"]:
        return False
    if "fault_type_not" in conditions and fault_type in conditions["fault_type_not"]:
        return False
    if "mechanism_in" in conditions and mechanism not in conditions["mechanism_in"]:
        return False
    if "mechanism_not" in conditions and mechanism in conditions["mechanism_not"]:
        return False
    if "pressure_ratio_gte" in conditions and not (pressure_ratio >= conditions["pressure_ratio_gte"]):
        return False
    # Bug修复2: 支持 component_not
    if "component_not" in conditions and component_type in conditions["component_not"]:
        return False
    # Bug修复3: 支持 component_type_in
    if "component_type_in" in conditions and component_type not in conditions["component_type_in"]:
        return False

    return True


def _check_P7_rules(dispatch, fault) -> dict:
    """
    检查派出岗位是否有针对当前故障的反例记录。

    分级策略（符合OSHA多雇主责任框架）：
    - primary 命中反例 → FAIL（主责，不可妥协）
    - support 命中反例 → WARN（辅责，需关注但不禁用）
    """
    primary_issues = []
    support_issues = []
    fault_type = fault.get("type", "")
    primary = dispatch.get("primary", "")
    support = dispatch.get("support", [])

    if not fault_type or not primary:
        return {"verdict": "PASS", "reasoning": "无岗位或无故障类型，跳过", "violations": []}

    counterexamples_path = KB_DIR / "counterexamples.json"
    if not counterexamples_path.exists():
        return {"verdict": "PASS", "reasoning": "无反例库，跳过", "violations": []}

    with open(counterexamples_path, "r", encoding="utf-8") as f:
        kb = json.load(f)

    ce_list = kb.get("counterexamples", [])

    # primary 反例检查
    for ce in ce_list:
        if ce.get("occ_id") != primary:
            continue
        if ce.get("fault_type") and ce.get("fault_type") != fault_type:
            continue
        conditions = ce.get("conditions", {})
        if _evaluate_conditions(conditions, fault):
            raw = ce.get("_raw_scenario", str(conditions))
            primary_issues.append(
                f"主岗 {primary} 命中反例：条件={raw}，原因={ce.get('rejection_reason','')}"
            )

    # support 反例检查（只记 WARN，不 FAIL）
    for occ_id in support:
        if not occ_id:
            continue
        for ce in ce_list:
            if ce.get("occ_id") != occ_id:
                continue
            if ce.get("fault_type") and ce.get("fault_type") != fault_type:
                continue
            conditions = ce.get("conditions", {})
            if _evaluate_conditions(conditions, fault):
                raw = ce.get("_raw_scenario", str(conditions))
                support_issues.append(
                    f"辅助岗 {occ_id} 命中反例：条件={raw}，原因={ce.get('rejection_reason','')}"
                )

    if primary_issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(primary_issues), "violations": primary_issues}
    if support_issues:
        return {"verdict": "WARN", "reasoning": "; ".join(support_issues), "violations": support_issues}
    return {"verdict": "PASS", "reasoning": "无反例命中", "violations": []}


# ── P1: 工艺安全（规则版本）─────────────────────────────
def _check_P1_rules(dispatch, fault) -> dict:
    issues = []
    pressure_ratio = fault.get("pressure_ratio", 0)

    if pressure_ratio >= 0.85:
        if "OCC_001" not in (dispatch.get("support", []) + [dispatch.get("primary", "")]):
            issues.append("高压运行(pressure_ratio≥0.85)但未追加阴极保护工程师(OCC_001)")
    if fault.get("has_ffs_trigger"):
        if "OCC_014" not in (dispatch.get("support", []) + [dispatch.get("primary", "")]):
            issues.append("FFS触发但未追加应力分析工程师(OCC_014)")
    has_welding = any(
        o in (dispatch.get("support", []) + [dispatch.get("primary", "")])
        for o in ["OCC_008", "OCC_009"]
    )
    if has_welding:
        if "OCC_037" not in (dispatch.get("support", []) + [dispatch.get("primary", "")]):
            issues.append("焊接工程师已派出但未追加试压工程师(OCC_037)")

    if issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(issues), "violations": issues}
    return {"verdict": "PASS", "reasoning": "工艺安全检查通过", "violations": []}


# ── P2: 应急响应（规则版本）─────────────────────────────
def _check_P2_rules(dispatch, fault) -> dict:
    issues = []
    severity = fault.get("severity", 0)

    if severity >= 4:
        if dispatch.get("escalation") not in ["需要升级"]:
            issues.append(f"严重故障(severity={severity})未标注升级")
        if severity == 5:
            for occ in ["OCC_029", "OCC_030"]:
                if occ not in (dispatch.get("support", []) + [dispatch.get("primary", [])]):
                    issues.append(f"危急(severity=5)故障未派出{occ}")

    if issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(issues), "violations": issues}
    return {"verdict": "PASS", "reasoning": "应急响应检查通过", "violations": []}


# ── P3: 资质合规（规则版本）─────────────────────────────
def _check_P3_rules(dispatch, fault) -> dict:
    if not dispatch.get("primary") and not dispatch.get("support"):
        return {"verdict": "FAIL", "reasoning": "派工方案无任何岗位", "violations": ["primary和support均为空"]}
    return {"verdict": "PASS", "reasoning": "资质合规检查通过", "violations": []}


# ── P5: 优先级（规则版本）─────────────────────────────
def _check_P5_rules(dispatch, fault) -> dict:
    issues = []
    severity = fault.get("severity", 0)

    if severity >= 4:
        crew = dispatch.get("crew", "")
        if not crew.startswith("CREW_EMERGENCY"):
            issues.append(f"严重故障(severity={severity})未派应急班组(CREW_EMERGENCY*)")

    if issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(issues), "violations": issues}
    return {"verdict": "PASS", "reasoning": "优先级检查通过", "violations": []}


# ── 统一入口 ──────────────────────────────────────
RULES_CHECKS = {
    "P1": _check_P1_rules,
    "P2": _check_P2_rules,
    "P3": _check_P3_rules,
    "P4": _check_P4_rules,
    "P5": _check_P5_rules,
    "P6": _check_P6_rules,
    "P7": _check_P7_rules,  # 反例过滤
}


def verify_rules_only(dispatch: dict, fault: dict) -> dict:
    """
    纯规则版本验证（LLM 降级时使用）
    """
    results = {}
    failed = []

    for pid, check_fn in RULES_CHECKS.items():
        result = check_fn(dispatch, fault)
        results[pid] = result
        if result.get("verdict") == "FAIL":
            failed.append(pid)

    return {
        "overall": "PASS" if not failed else "FAIL",
        "failed": failed,
        "details": results,
    }
