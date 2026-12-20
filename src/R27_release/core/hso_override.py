"""
HSO 硬约束引擎（动态版）
静态规则 + 从 antipattern 分析结果中自动学习的动态规则
"""
from typing import Optional
import json
from pathlib import Path

from experiment.namespace import (
    get_current_namespace,
    get_namespace_path,
    ensure_namespace_dir,
)


def _get_antipattern_file():
    return get_namespace_path("antipatterns.jsonl")


def _get_dynamic_rules_file():
    return get_namespace_path("hso_dynamic_rules.jsonl")

# ── 静态 HSO 规则 ────────────────────────────────
HSO_MANDATORY_STATIC = {
    ("FAULT_LEAK", 4): ["OCC_033"],
    ("FAULT_LEAK", 5): ["OCC_029", "OCC_033", "OCC_030", "OCC_014"],
    ("FAULT_RUPTURE", 5): ["OCC_029", "OCC_028", "OCC_030", "OCC_031"],
    ("FAULT_GSPT", 5): ["OCC_029", "OCC_030", "OCC_031"],
}

# R26 F3: canonical crew registry — exact match only.
VALID_CREW_IDS = frozenset([
    "CREW_EMERGENCY", "CREW_INSPECTION", "CREW_CONSTRUCTION", "CREW_NDT",
])
SEVERITY_ESCALATION = {4: "WARN", 5: "CRITICAL"}
PRESSURE_RATIO_BAN = 0.85


def _load_dynamic_rules() -> dict:
    """
    从 hso_dynamic_rules.jsonl 加载 antipattern 自学习的动态 HSO 规则。
    由 antipattern_recorder 在 antipattern ≥3 次时写入。
    使用 JSONL 格式，append-only，避免并发写入竞争。
    """
    dynamic_rules_file = _get_dynamic_rules_file()
    if not dynamic_rules_file.exists():
        return {}

    # 聚合：(fault_type, severity) → set(occ_id)
    aggregated: dict[tuple, list] = {}

    try:
        with open(dynamic_rules_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                fault_type = record.get("fault_type", "")
                severity = record.get("severity", 0)
                occ_id = record.get("occ_id", "")
                if fault_type and severity and occ_id:
                    key = (fault_type, severity)
                    if key not in aggregated:
                        aggregated[key] = []
                    if occ_id not in aggregated[key]:
                        aggregated[key].append(occ_id)
    except (FileNotFoundError, IOError):
        return {}

    return aggregated


def get_active_hso_rules() -> dict:
    """
    返回当前活跃的 HSO 规则（静态 + 动态合并）
    动态规则追加到静态规则末尾，不覆盖
    """
    static = dict(HSO_MANDATORY_STATIC)
    dynamic = _load_dynamic_rules()

    for (fault_type, severity), occs in dynamic.items():
        key = (fault_type, severity)
        existing = static.get(key, [])
        for occ in occs:
            if occ not in existing:
                existing.append(occ)
        static[key] = existing

    return static


def apply_hso_override(dispatch: dict, fault: dict) -> dict:
    """
    对 LLM 派工推荐应用 HSO 硬约束（静态 + 动态）
    """
    override_reasons = []
    fault_type = fault.get("type", "")
    severity = fault.get("severity", 0)
    pressure_ratio = fault.get("pressure_ratio", 0)

    dispatch = dict(dispatch)
    dispatch["override_reasons"] = []

    # 1. 严重度升级 + 班组强制
    if severity >= 4:
        # 不覆盖已有的escalation值（来自risk_assessment），只补充crew
        if not dispatch.get("escalation"):
            dispatch["escalation"] = SEVERITY_ESCALATION.get(severity, "WARN")
        crew = dispatch.get("crew", "")
        # R26 F3: exact registry membership, not a prefix test. A value such as
        # "CREW_EMERGENCY_01" is NOT a legal crew ID and must not be accepted as
        # one; the original raw value is preserved for audit.
        # R27-P5FIX: the emergency-crew requirement is about the ROLE of the crew,
        # not only about ID validity. A legal-but-non-emergency tier (INSPECTION /
        # CONSTRUCTION / NDT) must still be upgraded, as in the base release.
        # Invalid IDs are still recorded for the PRE_RAW integrity check.
        if crew != "CREW_EMERGENCY":
            if crew not in VALID_CREW_IDS:
                dispatch.setdefault("_invalid_crew_raw", crew)
            dispatch["crew"] = "CREW_EMERGENCY"
            override_reasons.append(
                f"HSO强制: severity≥4 → CREW_EMERGENCY（原值 {crew!r}）")

    # 2. 动态 HSO 规则
    active_hso = get_active_hso_rules()
    mandatory_key = (fault_type, severity)
    if mandatory_key in active_hso:
        required = active_hso[mandatory_key]
        current_primary = dispatch.get("primary", "")
        current_support = list(dispatch.get("support", []))

        # severity=5 时，OCC_029（现场应急指挥）必须升为 primary
        if severity == 5 and "OCC_029" in required:
            if current_primary != "OCC_029":
                # 原primary降为support（如果不在required里）
                if current_primary and current_primary not in required:
                    current_support.insert(0, current_primary)
                    override_reasons.append(f"HSO强制: severity=5 → 主岗更换为OCC_029，原主岗{current_primary}移至support")
                dispatch["primary"] = "OCC_029"

        # 其余必派岗位加入support
        for occ in required:
            if occ != dispatch.get("primary") and occ not in current_support:
                current_support.append(occ)
                override_reasons.append(f"HSO强制派出:{occ}")
        dispatch["support"] = current_support

    # 3. 工艺禁带压
    if pressure_ratio >= PRESSURE_RATIO_BAN:
        dispatch["pressure_ban"] = True
        override_reasons.append(
            f"工艺禁带压(压力比{pressure_ratio:.2f}≥{PRESSURE_RATIO_BAN})"
        )
        if "OCC_001" not in dispatch.get("support", []):
            dispatch.setdefault("support", []).insert(0, "OCC_001")
            override_reasons.append("追加OCC_001(阴保)支持不停输作业")

    # 4. 焊接修复必追加试压
    has_welding = any(
        o in (dispatch.get("support", []) + [dispatch.get("primary", "")])
        for o in ["OCC_008", "OCC_009"]
    )
    if has_welding:
        if "OCC_037" not in dispatch.get("support", []):
            dispatch.setdefault("support", []).append("OCC_037")
            override_reasons.append("焊接修复→追加OCC_037(试压工程师)")

    # 5. FFS触发必追加FFS工程师
    if fault.get("has_ffs_trigger"):
        if "OCC_014" not in dispatch.get("support", []):
            dispatch.setdefault("support", []).append("OCC_014")
            override_reasons.append("FFS触发→追加OCC_014(应力分析工程师)")

    dispatch["override_reasons"] = override_reasons
    dispatch["_hso_source"] = {
        "static": list(HSO_MANDATORY_STATIC.keys()),
        "dynamic": _load_dynamic_rules(),
    }
    return dispatch


def check_confidence_threshold(dispatch: dict, threshold: float = 0.4) -> dict:
    if dispatch.get("confidence", 1.0) < threshold:
        dispatch["review_flag"] = "复核"
        dispatch["review_reason"] = f"置信度{dispatch.get('confidence'):.0%}低于{threshold:.0%}"
    return dispatch
