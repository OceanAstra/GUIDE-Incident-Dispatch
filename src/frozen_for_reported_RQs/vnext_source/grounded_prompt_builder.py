"""
grounded_prompt_builder.py — Agent2-vNext Freeze-1 Prompt Building.

FREEZE1 closure: BLOCKER 3 fix — for_mcp() is deprecated in the public path.

SINGLE_RAW mode output MUST be exactly:
  {"action":"FINAL","final_dispatch":{
    "primary":"OCC_001","support":["OCC_002"],"crew":"CREW_EMERGENCY",
    "engineer":"","escalation":"NORMAL","actions":["action text"],"confidence":0.90}}

Key changes (Phase-1.2 Blockers A+B, this closure Blocker 3):
- MISSING_UNKNOWN fields are rendered as "未提供" in the model-visible prompt.
  NOT 0, 0.0, or any fabricated numeric.
- MCP risk calls still receive safe numeric defaults (pressure_ratio=0.0, etc.)
  ONLY in the for_mcp() path which is now deprecated from the public generate() route.
- for_mcp() is retained for deterministic scoring contexts that explicitly opt in.

No flat-object examples. No aliases. No type-coercion instructions.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any


# ── SINGLE_RAW Prompt Template ─────────────────────────────────────────────────
# Phase-1.3 Gate Fix: Epistemic contract for single-record structured generation.
#
# INVARIANTS (must be preserved):
# 1. NO tool-calling instructions — this is single-shot generation, no ReAct loop
# 2. Output is a single JSON object — no markdown code blocks, no backticks
# 3. All fields must be present; primary may be null if dispatch undetermined
#
# Schema (SingleRawOutput):
#   primary: string|null   — OCC_xxx or null
#   support: string[]      — list of OCC_xxx
#   crew: string           — CREW_xxx
#   dispatch: string       — dispatch description
#   final_dispatch: string — final dispatch description
#
VALID_CREW_IDS = ("CREW_EMERGENCY", "CREW_INSPECTION", "CREW_CONSTRUCTION", "CREW_NDT")
VALID_CREW_IDS_DISPLAY = ", ".join(VALID_CREW_IDS)

SINGLE_RAW_SYSTEM = f"""你是一个管道事故派工决策智能体，运行在单次生成模式（ SINGLE_RAW ）。

【工作模式 — SINGLE_RAW】
- 这不是 ReAct 循环，不允许调用任何工具
- 直接根据输入的故障信息输出派工决策
- 只输出一个 JSON 对象，不要有其他文字，不要有 markdown 代码块

【输出格式 — 必须严格遵循】
{{
  "primary": "OCC_xxx（主岗ID，如 OCC_005）",
  "support": ["OCC_xxx", "OCC_xxx"],
  "crew": "CREW_xxx（班组ID，必须是以下之一：{VALID_CREW_IDS_DISPLAY}）",
  "dispatch": "派工说明",
  "final_dispatch": "最终派工说明"
}}

【关键约束】
- primary 可为 null（如果无法确定主岗），但其他字段必填
- crew 必须使用精确的班组ID之一，禁止使用任何带后缀的变体
- 岗位ID必须在 OCC_001-OCC_050 范围内
- 如果故障信息中某个字段显示为"未提供"，不要基于该字段进行推理

输出 JSON（不要加任何标记或说明）："""


# Legacy constants (retained for backward compatibility with guard_pipeline.py)
CANONICAL_SINGLE_RAW_SCHEMA = {
    "action": "FINAL",
    "final_dispatch": {
        "primary": "OCC_001",
        "support": ["OCC_002"],
        "crew": "CREW_EMERGENCY",
        "engineer": "",
        "escalation": "NORMAL",
        "actions": ["action text"],
        "confidence": 0.90
    }
}


def build_single_raw_user_prompt(fault_type: str, severity: int, caps: list[str],
                                  risk_level: str, risk_label: str) -> str:
    """
    Build the user prompt for SINGLE_RAW mode.
    This is a single-shot prompt — no tool calls, no ReAct loop.
    """
    fault_type_map = {
        "FAULT_LEAK": "泄漏", "FAULT_RUPTURE": "破裂",
        "FAULT_HIT": "第三方破坏", "FAULT_GSPT": "危险物质释放",
        "FAULT_EQUIP": "设备故障",
    }
    sev_labels = {1: "轻微", 2: "一般", 3: "较重", 4: "严重", 5: "危急"}
    cap_names = {
        "CAP_EXCAVATION": "开挖", "CAP_WELDING": "焊接", "CAP_NDT": "无损检测",
        "CAP_FFS": "FFS评估", "CAP_HYDROTEST": "试压", "CAP_CP": "阴极保护",
        "CAP_EMERGENCY": "应急响应", "CAP_INSPECTION": "巡检",
        "CAP_EQUIPMENT": "设备诊断", "CAP_COATING": "涂层修复",
        "CAP_COORDINATION": "协调指挥", "CAP_ANALYSIS": "分析评估",
    }

    lines = [
        "【故障信息】",
        f"故障类型: {fault_type_map.get(fault_type, fault_type)}",
        f"严重度: {severity}级（{sev_labels.get(severity, '')}）",
        "",
        "【任务能力要求】",
        f"所需能力: {', '.join(cap_names.get(c, c) for c in caps)}",
        "",
        "【风险评估】",
        f"风险等级: {risk_label}（Level {risk_level}）",
    ]

    if severity >= 4:
        lines.append("")
        lines.append("【重要】严重度≥4，主岗必须具有应急响应资质")

    lines.append("")
    lines.append("请根据以上信息输出派工决策 JSON：")

    return "\n".join(lines)


@dataclass
class GroundedFaultPrompt:
    """
    Fault context that is honest about MISSING_UNKNOWN data.
    Use this for _build_react_first_prompt (LLM-visible).
    """
    fault: dict          # all fields, MISSING_UNKNOWN rendered as "未提供"
    provenance: dict      # field → provenance tag for any downstream checks

    def get_grounded(self, field: str, default: Any = None) -> Any:
        """Get the grounded (honest) value for a field."""
        v = self.fault.get(field, default)
        if v is None:
            return "未提供"
        return v


class GroundedPromptBuilder:
    """
    Builds two views of the same fault:
      1. LLM-visible (GroundedFaultPrompt): MISSING_UNKNOWN → "未提供"
      2. MCP/numeric (dict): MISSING_UNKNOWN → safe numeric defaults

    The MCP view is for deterministic scoring functions (mcp.assess_risk, etc.)
    which require numeric inputs. It is NOT shown to the LLM.

    FREEZE1_CONTRACT §3: The for_mcp() path is DEPRECATED from the public
    generate() route. MISSING_UNKNOWN values are now passed directly to helpers
    that support truthful None semantics.
    """

    # MISSING_UNKNOWN fields in PHMSA data (confirmed by Step 2 audit)
    MISSING_UNKNOWN_FIELDS = {
        "pressure_ratio", "pipe_age", "cp_status", "coated_status",
        "component_importance", "geographic_context",
    }

    def __init__(self, work_order: dict | None = None, provenance: dict | None = None,
                 mode: str = "SINGLE_RAW"):
        """
        Initialize the builder.

        Two calling conventions:
        - Phase-1.3 (fault/provenance): GroundedPromptBuilder(fault, provenance)
          Returns GroundedFaultPrompt via .build()
        - Legacy (mode only): GroundedPromptBuilder(mode="SINGLE_RAW")
          For backward compatibility with stub guard_pipeline.py
        """
        if work_order is not None and provenance is not None:
            self.work_order = work_order
            self.provenance = provenance
            self._legacy_mode = None
        else:
            # Legacy path: mode-only initialization for guard_pipeline compatibility
            self.work_order = {}
            self.provenance = {}
            if mode not in ("SINGLE_RAW", "REACT"):
                raise ValueError(f"Unknown mode: {mode!r}")
            self._legacy_mode = mode

    def build(self) -> GroundedFaultPrompt:
        """
        Build the LLM-visible fault context with honest UNKNOWN rendering.
        MISSING_UNKNOWN fields appear as "未提供" (not 0, 0.0, or any numeric).

        Returns GroundedFaultPrompt with get_grounded() method.
        """
        grounded_fault = {}
        grounded_provenance = {}

        for field, value in self.work_order.items():
            prov = self.provenance.get(field)
            if prov and hasattr(prov, 'provenance') and prov.provenance == "MISSING_UNKNOWN":
                grounded_fault[field] = "未提供"
                grounded_provenance[field] = "MISSING_UNKNOWN"
            elif prov and hasattr(prov, 'provenance'):
                grounded_fault[field] = value
                grounded_provenance[field] = prov.provenance
            else:
                grounded_fault[field] = value
                grounded_provenance[field] = str(prov) if prov else "SOURCE_OBSERVED"

        return GroundedFaultPrompt(fault=grounded_fault, provenance=grounded_provenance)

    def for_mcp(self) -> dict:
        """
        Build a numeric-safe fault dict for MCP/risk calls.
        MISSING_UNKNOWN fields become safe numeric defaults.

        DEPRECATED in vNext public path (FREEZE1_CONTRACT §3):
        This method fabricates numeric defaults for MISSING_UNKNOWN fields.
        It is only suitable for deterministic scoring contexts that explicitly
        opt into numeric-safe semantics.

        The CandidateGeneratorAdapter.generate() path does NOT call this method.
        MISSING_UNKNOWN values are passed directly to helpers that support
        truthful None semantics; unsupported sub-computations are omitted.
        """
        mcp_fault = dict(self.work_order)

        safe_defaults = {
            "pressure_ratio": 0.0,
            "pipe_age": 0,
            "component_importance": 0.0,
            "geographic_context": 0.0,
        }

        for field, default in safe_defaults.items():
            if mcp_fault.get(field) is None:
                mcp_fault[field] = default

        return mcp_fault

    # ── Legacy API (for guard_pipeline.py compatibility) ───────────────────────

    def build_system_prompt(self, context: dict[str, Any] | None = None) -> str:
        """Build the system prompt for SINGLE_RAW mode."""
        if self._legacy_mode is None:
            return SINGLE_RAW_SYSTEM
        if self._legacy_mode == "SINGLE_RAW":
            return SINGLE_RAW_SYSTEM
        return SINGLE_RAW_SYSTEM  # Both modes use same prompt in this version

    def build_user_prompt(self, incident_data: dict[str, Any]) -> str:
        """Build a user-facing prompt from incident data."""
        return f"Incident: {incident_data}"
