"""
Constitution AI - 规则降级版本
当 LLM 不可用时，用规则函数做判断
保留原始 principles.py 的判断逻辑
"""
from pathlib import Path
import json

KB_DIR = Path("/root/autodl-tmp/nie-agent-work/KB")

# ── Canonical crew registry (exact IDs only) ───────────────────────────────
# Source of truth: KB/crew_registry.json (4 类班组). Mirrors
# vnext_source/ontology_integrity.py::VALID_CREW_IDS.
# R26 F3: prefix matching ("CREW_EMERGENCY_01") must NOT count as valid.
VALID_CREW_IDS = frozenset([
    "CREW_EMERGENCY", "CREW_INSPECTION", "CREW_CONSTRUCTION", "CREW_NDT",
])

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
# ── R26 F4: rule-level three-state condition evaluation ────────────────────
# Every condition key is mapped to the fault field it reads. A condition whose
# field is MISSING_UNKNOWN (None or absent) yields UNKNOWN **only if** it was not
# already excluded by a decidable condition.
_CONDITION_FIELD = {
    "min_severity": "severity",
    "max_severity": "severity",
    "severity_eq": "severity",
    "severity": "severity",
    "fault_type_not": "type",
    "mechanism_in": "mechanism",
    "mechanism_not": "mechanism",
    "pressure_ratio_gte": "pressure_ratio",
    "component_not": "component_type",
    "component_type_in": "component_type",
    "component_type": "component_type",
    "high_consequence_area": "high_consequence_area",
}

_UNKNOWN = object()


def _field_value(fault: dict, field: str):
    """Return the fault value, or _UNKNOWN when it is absent/None."""
    v = fault.get(field, None)
    return _UNKNOWN if v is None else v


def _evaluate_conditions_tristate(conditions: dict, fault: dict) -> str:
    """Return 'MATCH' | 'NO_MATCH' | 'UNKNOWN' for one counterexample.

    Order matters: decidable conditions are checked first, so a rule that is
    already excluded by a known field is reported NO_MATCH and never masked by
    an unrelated missing field. Only conditions that survive that sweep can
    turn the verdict into UNKNOWN.
    """
    if not conditions:
        return "MATCH"

    cache: dict = {}

    def val(field):
        if field not in cache:
            cache[field] = _field_value(fault, field)
        return cache[field]

    undecidable = []
    for key, expected in conditions.items():
        field = _CONDITION_FIELD.get(key)
        if field is None:
            # Unknown condition key: cannot decide, do not silently pass it.
            undecidable.append(key)
            continue
        v = val(field)
        if v is _UNKNOWN:
            undecidable.append(key)
            continue

        if key == "min_severity":
            if not (v >= expected):
                return "NO_MATCH"
        elif key == "max_severity":
            if not (v <= expected):
                return "NO_MATCH"
        elif key in ("severity_eq", "severity"):
            if v != expected:
                return "NO_MATCH"
        elif key == "fault_type_not":
            if v in expected:
                return "NO_MATCH"
        elif key == "mechanism_in":
            if v not in expected:
                return "NO_MATCH"
        elif key == "mechanism_not":
            if v in expected:
                return "NO_MATCH"
        elif key == "pressure_ratio_gte":
            if not (v >= expected):
                return "NO_MATCH"
        elif key == "component_not":
            if v in expected:
                return "NO_MATCH"
        elif key == "component_type_in":
            if v not in expected:
                return "NO_MATCH"
        elif key == "component_type":
            if v != expected:
                return "NO_MATCH"
        elif key == "high_consequence_area":
            if expected is not None and v != expected:
                return "NO_MATCH"

    return "UNKNOWN" if undecidable else "MATCH"


def _evaluate_conditions(conditions: dict, fault: dict) -> bool:
    """Backward-compatible bool wrapper: True only for a definite MATCH.

    Existing callers that treat this as "does this counterexample apply" keep
    their meaning; callers that need the third state use the tristate function.
    """
    return _evaluate_conditions_tristate(conditions, fault) == "MATCH"


def _check_P7_rules(dispatch, fault) -> dict:
    """
    检查派出岗位是否有针对当前故障的反例记录。

    分级策略（符合OSHA多雇主责任框架）：
    - primary 命中反例 → FAIL（主责，不可妥协）
    - support 命中反例 → WARN（辅责，需关注但不禁用）
    - 只有缺失字段实质影响某条反例真假时，该条才 UNKNOWN（R26 F4）

    R26 F4 变更：不再因为 `pressure_ratio` 缺失就让整个 P7 弃权。
    改为逐条反例三态求值：
      * 已可判定为不适用的反例 → 直接排除（不受缺失字段影响）；
      * 已可判定为命中的反例 → 计入 FAIL/WARN，不会被别的未知条件遮蔽；
      * 只有"条件里确实读了缺失字段、且此前没有任何可判定条件排除它"的反例才 UNKNOWN。
    确定的 FAIL 优先级高于 UNKNOWN（见 aggregation 处的返回）。
    """
    primary_issues = []
    support_issues = []
    undecidable = []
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

    def _scan(occ_ids, bucket, label):
        for occ_id in occ_ids:
            if not occ_id:
                continue
            for ce in ce_list:
                if ce.get("occ_id") != occ_id:
                    continue
                if ce.get("fault_type") and ce.get("fault_type") != fault_type:
                    continue
                conditions = ce.get("conditions", {})
                verdict = _evaluate_conditions_tristate(conditions, fault)
                raw = ce.get("_raw_scenario", str(conditions))
                if verdict == "MATCH":
                    bucket.append(
                        f"{label} {occ_id} 命中反例：条件={raw}，原因={ce.get('rejection_reason','')}"
                    )
                elif verdict == "UNKNOWN":
                    undecidable.append(
                        f"{label} {occ_id} 反例无法评价（条件依赖缺失字段）：条件={raw}"
                    )

    _scan([primary], primary_issues, "主岗")
    _scan(list(support), support_issues, "辅助岗")

    # Definite violations always win over epistemic uncertainty.
    if primary_issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(primary_issues),
                "violations": primary_issues, "undecidable": undecidable,
                "aggregation": "FAIL_wins_over_UNKNOWN"}
    if support_issues:
        return {"verdict": "WARN", "reasoning": "; ".join(support_issues),
                "violations": support_issues, "undecidable": undecidable,
                "aggregation": "WARN"}
    if undecidable:
        return {"verdict": "NOT_EVALUABLE", "reasoning": "; ".join(undecidable),
                "violations": undecidable, "undecidable": undecidable,
                "aggregation": "UNKNOWN_only"}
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
    """R26 F1: a dispatch MUST name a primary occupation.

    Before R26 this rule only failed when primary AND support were both empty,
    so `primary="", support=["OCC_033"]` passed and could reach ACCEPT.
    The primary is never auto-filled: the raw candidate is preserved and the
    violation is reported.
    """
    issues = []
    primary = dispatch.get("primary")
    if primary is None or not str(primary).strip():
        issues.append("P3:PRIMARY_REQUIRED 派工方案未指定主责岗位(primary 为空)")
    if not dispatch.get("support") and not (primary and str(primary).strip()):
        issues.append("派工方案无任何岗位")
    if issues:
        return {"verdict": "FAIL", "reasoning": "; ".join(issues), "violations": issues,
                "code": "PRIMARY_REQUIRED"}
    return {"verdict": "PASS", "reasoning": "资质合规检查通过", "violations": []}


# ── P5: 优先级（规则版本）─────────────────────────────
def _check_P5_rules(dispatch, fault) -> dict:
    issues = []
    severity = fault.get("severity", 0)

    if severity >= 4:
        crew = dispatch.get("crew", "")
        # R27-P5FIX: P5 is the emergency-crew requirement, so exact value matching
        # against CREW_EMERGENCY is the predicate. Registry membership (F3) governs
        # ID validity and is enforced separately by the integrity check; testing
        # membership here let INSPECTION/CONSTRUCTION/NDT satisfy P5 at severity>=4.
        if crew != "CREW_EMERGENCY":
            issues.append(
                f"严重故障(severity={severity})未派应急班组(需 CREW_EMERGENCY，实得 {crew!r})")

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
