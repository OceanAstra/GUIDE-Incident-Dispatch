"""
Phase-1.3 CandidateGeneratorAdapter — Strict Schema Parser.
FREEZE1 closure: Blockers 3+4 fixed.

Changes from Phase-1.2:
- BLOCKER 3 (this closure): Removed unused `mcp_fault = GroundedPromptBuilder(...).for_mcp()`
  which fabricated numeric defaults (pressure_ratio=0.0 etc.) never used in the LLM path.
  FREEZE1_CONTRACT §3: MISSING_UNKNOWN must never become 0/0.0/False/NORMAL in vNext
  generation/verification context. Allowed: pass None if helper supports it; omit
  unsupported sub-computation; return PARTIAL; return NOT_EVALUABLE.
  The `for_mcp()` method remains defined in grounded_prompt_builder.py for backward
  compatibility with deterministic scoring contexts that explicitly opt into numeric-safe
  semantics, but is NOT called from the CandidateGeneratorAdapter public generate() path.
- BLOCKER 4 (this closure): Replaced module-local `_CALL_BUDGET = {"remaining": 2}`
  with disk-persistent budget_ledger.check_available() / budget_ledger.charge().
  Every provider invocation is now guarded by the persistent ledger; process restart
  does not reset the counter. experiment_id and selected_case_uids fields added per
  FREEZE1_CONTRACT §4.
- SINGLE_RAW parser is STRICT: rejects known aliases and type mismatches with SCHEMA_ERROR.
"""
from __future__ import annotations
import time
import json
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path("/root/autodl-tmp/nie-agent-work")
import sys
sys.path.insert(0, str(PROJECT_ROOT))

from LLM调用层.派工决策步骤.action_decider import ActionDecider
from core.agent import run_dispatch
from vnext_source.contracts import (
    CandidateDispatch,
    ExecutionStatus,
    VerificationContext,
    GenerationTrace,
    GenerationResult,
    SchemaValidationError,
    SchemaValidationResult,
    SCHEMA_VALIDATION_RULES,
)
from vnext_source.grounded_prompt_builder import GroundedPromptBuilder

# Import the persistent budget ledger (BLOCKER 4 fix)
from vnext_source import budget_ledger


_RAW_OUTPUT_DIR = Path(
    "/root/autodl-tmp/nie-agent-work/output/01_实验与阶段结果/AGENT2_VNEXT_FREEZE1_FINAL_CLOSURE_RESULT/live_micro/_raw_outputs"
)
_RAW_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ── Valid crew IDs (for prompt grounding) ──────────────────────────────────────
VALID_CREW_IDS = (
    "CREW_EMERGENCY", "CREW_INSPECTION", "CREW_CONSTRUCTION", "CREW_NDT"
)
VALID_CREW_IDS_DISPLAY = ", ".join(VALID_CREW_IDS)


# ── Fault type / severity maps (shared with _build_react_first_prompt) ──────────
FAULT_TYPE_MAP = {
    "FAULT_LEAK": "泄漏",
    "FAULT_RUPTURE": "破裂",
    "FAULT_HIT": "第三方破坏",
    "FAULT_GSPT": "危险物质释放",
    "FAULT_EQUIP": "设备故障",
}
SEV_LABELS = {1: "轻微", 2: "一般", 3: "较重", 4: "严重", 5: "危急"}


class CandidateGeneratorAdapter:
    """
    Phase-1.3 CandidateGenerator: truthful context with honest UNKNOWN rendering.

    Key grounding requirements (GROUNDING_INTEGRITY_CONTRACT §2 + Phase-1.2):
    - MISSING_UNKNOWN fields rendered as "未提供" in LLM prompt (NOT 0/0.0)
    - MCP calls pass original fault values (including None) — helpers handle None
      per FREEZE1_CONTRACT §3
    - Budget: every provider invocation guarded by disk-persistent budget_ledger

    BLOCKER 3 fix (this closure): Removed the unused mcp_fault = for_mcp() construction.
    The numeric-safe view is no longer built in the generate() path.
    """

    def __init__(self, llm_client=None, mcp_client=None):
        self.llm = llm_client
        self.mcp = mcp_client
        self._action_decider: Optional[ActionDecider] = None

    @property
    def action_decider(self) -> ActionDecider:
        if self._action_decider is None:
            self._action_decider = ActionDecider()
            if self.llm is not None:
                self._action_decider.llm = self.llm
            if self.mcp is not None:
                self._action_decider.mcp = self.mcp
        return self._action_decider

    # ── Truthful fault info (BLOCKER A fix) ─────────────────────────────────

    @staticmethod
    def _build_truthful_fault_info(fault: dict, provenance: dict) -> list:
        """
        Build 【初始故障信息】 lines with honest MISSING_UNKNOWN rendering.

        MISSING_UNKNOWN fields appear as "未提供" — NOT 0.0, NOT fabricated.
        This replaces ActionDecider._build_react_first_prompt hardcoded lines
        that used %.2f formatting (fabricating "0.00" for unknown pressure_ratio).
        """
        lines = []
        gpf = GroundedPromptBuilder(fault, provenance).build()

        # Fault type
        t = gpf.get_grounded("type", "")
        lines.append(f"故障类型: {FAULT_TYPE_MAP.get(t, t)}")

        # Severity
        sev = fault.get("severity", 0)
        lines.append(f"严重度: {sev}级（{SEV_LABELS.get(sev, '')}）")

        # Pressure ratio — honest
        pr = gpf.get_grounded("pressure_ratio")
        if pr == "未提供":
            lines.append("压力比: 未提供（数据缺失）")
        else:
            try:
                pr_val = float(pr)
                warning = " ⚠️禁带压" if pr_val >= 0.85 else ""
                lines.append(f"压力比: {pr_val:.2f}{warning}")
            except (TypeError, ValueError):
                lines.append(f"压力比: {pr}")

        # Pipe age — honest
        pa = gpf.get_grounded("pipe_age")
        if pa == "未提供":
            lines.append(f"管龄: 未提供（数据缺失）")
        else:
            lines.append(f"管龄: {pa}年")

        # Mechanism
        lines.append(f"机制: {gpf.get_grounded('mechanism', '')}")

        # CP status — honest
        lines.append(f"阴保: {gpf.get_grounded('cp_status', '')}")

        # Coated status — honest
        lines.append(f"防腐层: {gpf.get_grounded('coated_status', '')}")

        return lines

    def _inject_fault_info(self, base_prompt: str, fault: dict,
                           provenance: dict) -> str:
        """
        No-op: the new _build_singular_prompt already includes all incident context
        (narrative, derived fields, KB occupations, rules, counterexamples).
        This method is kept for compatibility but returns base_prompt unchanged.
        """
        return base_prompt

    # ── Singular prompt builder (no ReAct) ─────────────────────────────────

    def _build_singular_prompt(
        self, fault: dict, initial_context: dict, caps: list
    ) -> str:
        """
        Build a grounded prompt for SINGLE_RAW mode per GROUNDED_SINGLE_RAW_CONTEXT_CONTRACT.

        Enriches with: incident narrative, KB occupation candidates, fault mapping rules,
        counterexamples, and honest UNKNOWN rendering. No ReAct loop.
        """
        gpf = GroundedPromptBuilder(fault, {}).build()
        lines = []

        # ── A. Incident context ───────────────────────────────────────────────
        lines.append("=" * 50)
        lines.append("【事故信息 — SOURCE_OBSERVED】")
        # Derive source_family from canonical case_uid (set by WorkOrderAdapter)
        case_uid = fault.get("case_uid", "")
        if case_uid.startswith("PHMSA::"):
            source_family = case_uid.split("::")[1]
        else:
            source_family = fault.get("source_family", "未知")
        commodity = fault.get("commodity", "未知")
        narrative = fault.get("description", "")[:1500]
        lines.append(f"数据来源: {source_family}")
        lines.append(f"介质: {commodity}")
        lines.append(f"事故描述: {narrative}")
        if len(fault.get("description", "")) > 1500:
            lines.append(f"[注意: 描述被截断, 原始长度={len(fault.get('description',''))}]")

        # ── B. Derived fault info ─────────────────────────────────────────────
        lines.append("")
        lines.append("【故障属性 — PROJECT_DERIVED】")
        t = gpf.get_grounded("type", "")
        lines.append(f"故障类型: {FAULT_TYPE_MAP.get(t, t)}")
        sev = fault.get("severity", 0)
        lines.append(f"严重度: {sev}级（{SEV_LABELS.get(sev, '')}）")
        lines.append(f"机制: {gpf.get_grounded('mechanism', '')}")

        # ── C. Operational fields (KNOWN / UNKNOWN) ───────────────────────────
        lines.append("")
        lines.append("【运行参数】")
        pr = gpf.get_grounded("pressure_ratio")
        if pr == "未提供":
            lines.append("压力比: UNKNOWN（数据缺失）")
        else:
            try:
                pr_val = float(pr)
                warning = " ⚠️禁带压" if pr_val >= 0.85 else ""
                lines.append(f"压力比: {pr_val:.2f}{warning}")
            except (TypeError, ValueError):
                lines.append(f"压力比: {pr}")
        pa = gpf.get_grounded("pipe_age")
        if pa == "未提供":
            lines.append("管龄: UNKNOWN（数据缺失）")
        else:
            lines.append(f"管龄: {pa}年")
        cp = gpf.get_grounded("cp_status", "")
        lines.append(f"阴保状态: {cp if cp != '未提供' else 'UNKNOWN（数据缺失）'}")
        coated = gpf.get_grounded("coated_status", "")
        lines.append(f"防腐层: {coated if coated != '未提供' else 'UNKNOWN（数据缺失）'}")

        # ── D. Capability cues ────────────────────────────────────────────────
        # Use frozen deterministic inference when no caps passed
        effective_caps = caps if caps else self._infer_caps(fault)
        lines.append("")
        lines.append("【可用能力 — PROJECT_DERIVED capability cues】")
        if effective_caps:
            for cap in effective_caps:
                lines.append(f"  {cap}")
        else:
            lines.append("  (无可用能力线索)")

        # ── E. KB Occupation candidates ───────────────────────────────────────
        kb_occs = initial_context.get("kb_occupations", [])[:5]
        if kb_occs:
            lines.append("")
            lines.append("【岗位候选人 — KB_OCCUPATION_CANDIDATES】")
            lines.append("(仅列出参考, 不作为唯一正确答案)")
            for i, occ in enumerate(kb_occs, 1):
                occ_id = occ.get("id", "")
                title = occ.get("title_cn", "未标注")
                fcoverage = occ.get("fault_coverage", "未标注")
                # Render capabilities: only show if non-empty list
                occ_caps = occ.get("capabilities")
                if occ_caps and isinstance(occ_caps, list) and len(occ_caps) > 0:
                    caps_str = ", ".join(str(c) for c in occ_caps)
                else:
                    caps_str = "未标注"
                weight = occ.get("decision_weight", "未标注")
                lines.append(f"  [{i}] {occ_id} — {title}")
                lines.append(f"      覆盖故障: {fcoverage}")
                lines.append(f"      能力: {caps_str}")
                lines.append(f"      当前故障决策权重: {weight}")
        else:
            lines.append("")
            lines.append("【岗位候选人: 无可用KB数据】")

        # ── F. Fault mapping rules ─────────────────────────────────────────────
        fm = initial_context.get("fault_mapping", {})
        matched = fm.get("matched_rules", [])[:2]
        if matched:
            lines.append("")
            lines.append("【参考规则 — DETERMINISTIC RULE REFERENCE】")
            lines.append("⚠️ 规则参考, 非专家/实际派工真实答案")
            for r in matched:
                lines.append(f"  规则ID: {r.get('rule_id','?')}")
                lines.append(f"    主岗: {r.get('primary_occupation','?')}")
                lines.append(f"    辅岗: {r.get('support_occupations','?')}")
                lines.append(f"    班组: {r.get('crew','?')}")
                lines.append(f"    置信度: {r.get('confidence_base','?')}")

        # ── G. Counterexamples ────────────────────────────────────────────────
        pre_ce = initial_context.get("prefetched_counterexamples", {})
        if pre_ce and kb_occs:
            lines.append("")
            lines.append("【反例警示 — COUNTEREXAMPLE CONTEXT】")
            shown = 0
            for occ in kb_occs[:3]:
                occ_id = occ.get("id", "")
                ce = pre_ce.get(occ_id, {})
                if not ce:
                    continue
                # MCP schema: {found: bool, counterexamples: [], has_critical_rejection: bool}
                if not ce.get("found", False):
                    lines.append(f"  {occ_id}: 无反例记录")
                else:
                    counterexamples = ce.get("counterexamples", [])
                    if not counterexamples:
                        lines.append(f"  {occ_id}: 无反例记录")
                    else:
                        for cx in counterexamples:
                            reason = cx.get("rejection_reason", "未知")
                            alt = cx.get("suggested_alternative", "未知")
                            flag = cx.get("has_critical_rejection", False)
                            lines.append(f"  {occ_id}: ⚠️{reason}")
                            lines.append(f"    建议替代: {alt}")
                            if flag:
                                lines.append(f"    关键标记: 严重排除")
                shown += 1
                if shown >= 3:
                    break

        # ── H. Risk / epistemic state ─────────────────────────────────────────
        lines.append("")
        lines.append("【风险评估 — EPISTEMIC STATE】")
        risk = initial_context.get("risk", {})
        if risk:
            status = risk.get("status", "未知")
            if status == "NOT_EVALUABLE":
                reason = risk.get("reason", "数据不足")
                lines.append(f"  状态: NOT_EVALUABLE")
                lines.append(f"  原因: {reason}")
            else:
                lines.append(f"  风险等级: {risk.get('level', '未知')}")
                lines.append(f"  风险分数: {risk.get('score', '未知')}")

        # ── I. Decision instruction ───────────────────────────────────────────
        lines.append("")
        lines.append("【关键决策指令】")
        lines.append("请根据以上信息, 从岗位候选人中选择primary和support。")
        lines.append("- primary应覆盖当前故障类型")
        lines.append("- support应补充primary缺失的能力")
        lines.append("- 仅使用候选人列表中的岗位ID")
        lines.append("- 输出严格JSON格式")
        lines.append("")
        lines.append("【重要格式约束】")
        lines.append("JSON必须包含action字段为\"FINAL\", final_dispatch中escalation字段只允许: NORMAL、REQUIRED、CRITICAL。禁止使用HIGH、URGENT、SEVERE、EMERGENCY等值。")

        return "\n".join(lines)

    # ── generate() ───────────────────────────────────────────────────────────

    def generate(
        self,
        fault: dict,
        caps: list,
        provenance: dict | None = None,
        memory_context: dict | None = None,
        model: str = "unknown",
        provider: str = "unknown",
    ) -> GenerationResult:
        """
        Phase-1.2: provenance-aware, truthful UNKNOWN rendering, persistent budget.

        provenance: input_provenance dict from WorkOrderAdapter.build()
                    If None, all fields treated as SOURCE_OBSERVED.

        BLOCKER 4 fix (this closure): Replaced _CALL_BUDGET/consume_call() with
        budget_ledger.check_available() + budget_ledger.charge(). Budget is now
        disk-persistent and survives process restarts.
        """
        provenance = provenance or {}
        memory_context = memory_context or {}

        provenance = provenance or {}
        memory_context = memory_context or {}

        # ── Budget check + charge atomically (ACCEPTANCE Step 5) ────────────
        # charge() returns False if exhausted, True if within budget.
        # Every attempted provider call costs 1 — no refund on exception.
        start_time = time.time()
        if not budget_ledger.charge(
                amount=1,
                reason=f"generate call for {fault.get('type', 'unknown')}",
                phase="FREEZE1",
            ):
            return self._make_error_result(
                start_time=start_time,
                fallback_reason="CALL_BUDGET_EXHAUSTED",
                stop_reason="budget_exceeded",
                parse_status="budget_limit",
                model=model,
                provider=provider,
                error="Budget ledger exhausted before call.",
                memory_context=memory_context,
            )

        # ── Build LLM-visible fault context (GroundedFaultPrompt) ─────────────
        # MISSING_UNKNOWN → "未提供". No numeric fabrication.
        gpf = GroundedPromptBuilder(fault, provenance).build()

        # ── Build initial context ─────────────────────────────────────────────
        try:
            initial_context = self._build_initial_context(fault, memory_context)
        except Exception as e:
            return self._make_error_result(
                start_time=start_time,
                fallback_reason="PROMPT_BUILD_ERROR",
                stop_reason="error",
                parse_status="parse_error",
                model=model,
                provider=provider,
                error=f"_build_initial_context: {str(e)[:100]}",
                memory_context=memory_context,
            )

        # ── Build singular grounded prompt (no ReAct) ──────────────────────────
        try:
            react_prompt = self._build_singular_prompt(fault, initial_context, caps)
        except Exception as e:
            return self._make_error_result(
                start_time=start_time,
                fallback_reason="PROMPT_BUILD_ERROR",
                stop_reason="error",
                parse_status="parse_error",
                model=model,
                provider=provider,
                error=str(e),
                memory_context=memory_context,
            )

        # ── Inject truthful fault info block ─────────────────────────────────
        react_prompt = self._inject_fault_info(react_prompt, fault, provenance)

        # ── Call LLM ─────────────────────────────────────────────────────────
        llm_output = None
        raw_output_str = ""
        tool_calls = []
        iteration_count = 0
        stop_reason = "error"
        parse_status = "error"
        fallback_reason = ""

        try:
            raw_text = self.llm.complete(
                prompt=react_prompt,
                system=self._get_react_system_prompt(),
                temperature=0.0,
                max_tokens=1024,
                timeout=15,
            )
            raw_output_str = raw_text
        except Exception as e:
            fallback_reason = self._classify_provider_error(e)
            stop_reason = "provider_error"
            parse_status = "timeout" if "timeout" in fallback_reason.lower() else "error"
            raw_output_str = f"{{'error': '{str(e)}'}}"
            llm_output = None

        # Step 1 fix: parse JSON from raw text manually
        # Only attempt parse if no provider exception and raw text looks like JSON
        if stop_reason != "provider_error" and raw_output_str:
            if not raw_output_str.startswith("{'error':"):
                try:
                    llm_output = json.loads(raw_output_str)
                except json.JSONDecodeError as e:
                    llm_output = None
                    parse_status = "json_parse_error"
                    fallback_reason = f"PARSE_ERROR: INVALID_JSON"

        raw_file = self._save_raw_output(fault, raw_output_str)

        # ── Parse FINAL dispatch ─────────────────────────────────────────────
        candidate = None
        schema_error_msgs: tuple[str, ...] = ()
        if llm_output is not None:
            iteration_count = 1
            stop_reason = "FINAL"
            parse_status = "success"
            action = llm_output.get("action", "")
            final_dispatch = llm_output.get("final_dispatch") or {}

            if action == "FINAL":
                if isinstance(final_dispatch, dict) and final_dispatch.get("primary"):
                    parse_result = self._parse_final_dispatch(final_dispatch)
                    if parse_result.is_valid:
                        candidate = parse_result.candidate
                        schema_error_msgs = ()
                    else:
                        schema_error_msgs = tuple(
                            e.message for e in parse_result.schema_errors
                        )
                        first_err = parse_result.schema_errors[0]
                        if first_err.code == "RUNTIME_ERROR":
                            parse_status = "parse_error"
                            fallback_reason = f"PARSE_ERROR: {first_err.message}"
                        else:
                            parse_status = "SCHEMA_ERROR"
                            fallback_reason = f"SCHEMA_ERROR: {first_err.message}"
                        stop_reason = "error"
                        candidate = None
                else:
                    type_info = (
                        type(final_dispatch).__name__ if final_dispatch else "None"
                    )
                    parse_status = "parse_error"
                    fallback_reason = (
                        f"PARSE_ERROR: final_dispatch type={type_info}, "
                        f"value={str(final_dispatch)[:50]}"
                    )
                    stop_reason = "error"
            else:
                parse_status = "no_final"
                fallback_reason = "NO_FINAL"
                stop_reason = "iteration_limit"
                tool_calls = [action] if action else []

        latency_ms = (time.time() - start_time) * 1000
        trace = GenerationTrace(
            model=model,
            provider=provider,
            raw_output_file=str(raw_file),
            parse_status=parse_status,
            parsed_action=llm_output.get("action", "") if llm_output else stop_reason,
            iterations=iteration_count,
            read_only_tool_calls=tuple(tool_calls),
            stop_reason=stop_reason,
            latency_ms=latency_ms,
            schema_errors=schema_error_msgs,
        )
        exec_status = ExecutionStatus(
            converged=(candidate is not None),
            stop_reason=stop_reason,
            fallback_reason=fallback_reason,
            iteration_count=iteration_count,
            latency_ms=latency_ms,
        )
        return GenerationResult(
            candidate=candidate,
            execution_status=exec_status,
            # HOTFIX Blocker I: propagate from explicit memory_context, not hardcoded
            verification_context=VerificationContext.from_memory_context(memory_context),
            trace=trace,
            mode="SINGLE_RAW",
            raw_output=raw_output_str,
            parse_error=fallback_reason if parse_status == "parse_error" else "",
            schema_error="; ".join(schema_error_msgs),
        )

    # ── Supporting methods (Phase-1.1, unchanged) ─────────────────────────────

    def _get_react_system_prompt(self) -> str:
        return (
            "你是一个管道事故派工决策智能体，运行在 SINGLE_RAW 单次生成模式。\n"
            "【SINGLE_RAW 模式规则 — 必须严格遵守】\n"
            "1. 禁止调用任何工具，这是单次生成不是循环。\n"
            "2. 只输出一个 JSON 对象，不要有其他文字，不要有 markdown 代码块。\n"
            "3. JSON 必须包含以下字段：\n"
            '   {"action":"FINAL","final_dispatch":{\n'
            '     "primary":"OCC_xxx",\n'
            '     "support":["OCC_yyy"],\n'
            '     "crew":"CREW_xxx",\n'
            '     "engineer":"",\n'
            '     "escalation":"NORMAL",\n'
            '     "actions":[],\n'
            '     "confidence":0.9\n'
            "   }}\n"
            "4. 所有7个字段都是必填的。\n"
            f"5. 岗位ID: OCC_001-OCC_050，班组: {VALID_CREW_IDS_DISPLAY}\n"
            "6. 【重要】当某个字段显示为'未提供'时，不要基于该字段进行推理。\n"
            "7. 【关键】escalation字段只允许以下三个值之一：NORMAL、REQUIRED、CRITICAL。绝对不能输出HIGH、URGENT、SEVERE、EMERGENCY或其他任何值。"
        )

    def _build_initial_context(self, fault: dict, memory_context: dict) -> dict:
        """
        Build initial context from MCP calls.

        NOTE: MCP calls pass original fault values (including None for
        MISSING_UNKNOWN fields). Per FREEZE1_CONTRACT §3, helpers that
        accept None do so truthfully; helpers that cannot handle None
        must return PARTIAL/NOT_EVALUABLE rather than fabricating defaults.
        """
        if self.mcp is None:
            from 工具.mcp_client import get_mcp_client
            self.mcp = get_mcp_client()

        # 1C fix: UNKNOWN-safe MCP calls — guard against None pressure_ratio
        pressure_ratio = fault.get("pressure_ratio")
        if pressure_ratio is not None:
            risk = self.mcp.assess_risk(
                severity=fault.get("severity", 0),
                pressure_ratio=pressure_ratio,
                mechanism=fault.get("mechanism", ""),
            )
        else:
            risk = {"status": "NOT_EVALUABLE", "reason": "pressure_ratio MISSING_UNKNOWN"}

        # Use correct MCP method: query_occupations_by_fault
        occ_result = self.mcp.query_occupations_by_fault(
            fault_type=fault.get("type", ""),
        )
        occ_list = occ_result.get("occupations", []) if occ_result else []

        mapping = self.mcp.query_fault_mapping(
            fault_type=fault.get("type", ""),
            severity=fault.get("severity", 0),
            mechanism=fault.get("mechanism", ""),
            component_importance=fault.get("component_importance") or "",
        )
        ctx = VerificationContext.from_memory_context(memory_context)
        recall_records = []
        if ctx.recall_source == "recall":
            from vnext_source.case_identity import load_case_canonical
            recall_records = load_case_canonical(
                fault.get("type", "").replace("FAULT_", "").lower(),
                fault.get("report_number", "unknown"),
            ) or []

        pre_ce = {}
        for occ in occ_list[:3]:
            occ_id = occ.get("id", "")
            if occ_id:
                ce = self.mcp.check_counterexample(
                    occ_id=occ_id,
                    fault_type=fault.get("type", ""),
                    severity=fault.get("severity", 0),
                )
                pre_ce[occ_id] = ce

        return {
            "risk": risk,
            "kb_occupations": occ_list,
            "fault_mapping": mapping or {},
            "prefetched_counterexamples": pre_ce,
            "recall_records": recall_records,
        }

    def _infer_caps(self, fault: dict) -> list:
        cap_map = {
            "FAULT_LEAK": ["CAP_EXCAVATION", "CAP_WELDING", "CAP_NDT"],
            "FAULT_RUPTURE": ["CAP_EMERGENCY", "CAP_WELDING", "CAP_EXCAVATION", "CAP_NDT"],
            "FAULT_HIT": ["CAP_EMERGENCY", "CAP_EXCAVATION", "CAP_INSPECTION"],
            "FAULT_GSPT": ["CAP_EMERGENCY", "CAP_WELDING", "CAP_FFS", "CAP_HYDROTEST"],
            "FAULT_EQUIP": ["CAP_EQUIPMENT", "CAP_INSPECTION", "CAP_NDT"],
        }
        return cap_map.get(fault.get("type", ""), ["CAP_COORDINATION"])

    def _parse_final_dispatch(self, fd: dict) -> SchemaValidationResult:
        """
        Strict SINGLE_RAW parser — ALL 7 fields REQUIRED.
        Validates inner final_dispatch dict. Missing → SCHEMA_ERROR.
        No defaults, no coercion.
        """
        schema_errors: list[SchemaValidationError] = []
        REQUIRED_FIELDS = {"primary", "support", "crew", "engineer",
                           "escalation", "actions", "confidence"}

        # 1. Required key presence
        missing = REQUIRED_FIELDS - set(fd.keys())
        for field in sorted(missing):
            schema_errors.append(SchemaValidationError(
                code="MISSING_REQUIRED",
                message=f"Required field '{field}' is missing.",
                field=field, raw_value=None,
                allowed=tuple(REQUIRED_FIELDS),
            ))

        # 2. Type + constraint checks for present fields
        if "primary" in fd:
            if not isinstance(fd["primary"], str) or not fd["primary"]:
                schema_errors.append(SchemaValidationError(
                    code="MISSING_REQUIRED",
                    message="primary must be non-empty string.",
                    field="primary", raw_value=repr(fd["primary"])[:80],
                    allowed=("str",),
                ))
        if "support" in fd:
            if not isinstance(fd["support"], list):
                schema_errors.append(SchemaValidationError(
                    code="TYPE_MISMATCH",
                    message="support must be list.",
                    field="support", raw_value=type(fd["support"]).__name__,
                    allowed=("list",),
                ))
            else:
                for i, elem in enumerate(fd["support"]):
                    if not isinstance(elem, str):
                        schema_errors.append(SchemaValidationError(
                            code="TYPE_MISMATCH",
                            message=f"support[{i}] must be str.",
                            field="support", raw_value=repr(elem)[:80],
                            allowed=("str",),
                        ))
        if "crew" in fd:
            if not isinstance(fd["crew"], str):
                schema_errors.append(SchemaValidationError(
                    code="TYPE_MISMATCH",
                    message="crew must be string.",
                    field="crew", raw_value=type(fd["crew"]).__name__,
                    allowed=("str",),
                ))
        if "engineer" in fd:
            if not isinstance(fd["engineer"], str):
                schema_errors.append(SchemaValidationError(
                    code="TYPE_MISMATCH",
                    message="engineer must be string.",
                    field="engineer", raw_value=type(fd["engineer"]).__name__,
                    allowed=("str",),
                ))
        if "escalation" in fd:
            if not isinstance(fd["escalation"], str):
                schema_errors.append(SchemaValidationError(
                    code="TYPE_MISMATCH",
                    message="escalation must be string.",
                    field="escalation", raw_value=type(fd["escalation"]).__name__,
                    allowed=("str",),
                ))
            elif fd["escalation"] not in ("NORMAL", "REQUIRED", "CRITICAL"):
                schema_errors.append(SchemaValidationError(
                    code="INVALID_ESCALATION",
                    message=f"escalation must be NORMAL | REQUIRED | CRITICAL; got '{fd['escalation']}'.",
                    field="escalation", raw_value=fd["escalation"],
                    allowed=("NORMAL", "REQUIRED", "CRITICAL"),
                ))
        if "actions" in fd:
            if not isinstance(fd["actions"], list):
                schema_errors.append(SchemaValidationError(
                    code="TYPE_MISMATCH",
                    message="actions must be list.",
                    field="actions", raw_value=type(fd["actions"]).__name__,
                    allowed=("list",),
                ))
            else:
                for i, elem in enumerate(fd["actions"]):
                    if not isinstance(elem, str):
                        schema_errors.append(SchemaValidationError(
                            code="TYPE_MISMATCH",
                            message=f"actions[{i}] must be str.",
                            field="actions", raw_value=repr(elem)[:80],
                            allowed=("str",),
                        ))
        if "confidence" in fd:
            cv = fd["confidence"]
            if isinstance(cv, (int, float)):
                if not (0.0 <= cv <= 1.0):
                    schema_errors.append(SchemaValidationError(
                        code="CONSTRAINT_VIOLATION",
                        message=f"confidence {cv} outside [0.0,1.0].",
                        field="confidence", raw_value=cv,
                        allowed=("0.0", "1.0"),
                    ))
            else:
                schema_errors.append(SchemaValidationError(
                    code="TYPE_MISMATCH",
                    message="confidence must be a number.",
                    field="confidence", raw_value=type(cv).__name__,
                    allowed=("float", "int"),
                ))

        if schema_errors:
            return SchemaValidationResult(candidate=None, schema_errors=tuple(schema_errors))

        # 3. Build CandidateDispatch — direct key access, no defaults
        try:
            candidate = CandidateDispatch(
                primary=fd["primary"],
                support=tuple(fd["support"]),
                crew=fd["crew"],
                engineer=fd["engineer"],
                escalation=fd["escalation"],
                actions=tuple(fd["actions"]),
                confidence=float(fd["confidence"]),
            )
            return SchemaValidationResult(candidate=candidate, schema_errors=())
        except Exception as e:
            return SchemaValidationResult(
                candidate=None,
                schema_errors=(SchemaValidationError(
                    code="RUNTIME_ERROR",
                    message=f"Unexpected: {e}",
                    raw_value=type(fd).__name__,
                ),),
            )

    def _classify_provider_error(self, exc: Exception) -> str:
        msg = str(exc).lower()
        if "timeout" in msg:
            return "LLM_PROVIDER_TIMEOUT"
        if "rate" in msg:
            return "LLM_PROVIDER_RATE_LIMIT"
        if "connection" in msg:
            return "LLM_PROVIDER_CONNECTION_ERROR"
        if "auth" in msg or "key" in msg or "credential" in msg:
            return "LLM_PROVIDER_AUTH_ERROR"
        return "LLM_PROVIDER_UNCLASSIFIED_ERROR"

    def _make_error_result(
        self, start_time: float, fallback_reason: str,
        stop_reason: str, parse_status: str,
        model: str, provider: str, error: str = "",
        memory_context: dict | None = None,
    ) -> GenerationResult:
        latency_ms = (time.time() - start_time) * 1000
        trace = GenerationTrace(
            model=model,
            provider=provider,
            raw_output_file="",
            parse_status=parse_status,
            parsed_action=stop_reason,
            iterations=0,
            read_only_tool_calls=(),
            stop_reason=stop_reason,
            latency_ms=latency_ms,
        )
        exec_status = ExecutionStatus(
            converged=False,
            stop_reason=stop_reason,
            fallback_reason=fallback_reason,
            iteration_count=0,
            latency_ms=latency_ms,
        )
        return GenerationResult(
            candidate=None,
            execution_status=exec_status,
            # HOTFIX Blocker I: propagate from explicit memory_context
            verification_context=VerificationContext.from_memory_context(memory_context),
            trace=trace,
            mode="SINGLE_RAW",
            raw_output=error,
            parse_error=error,
            schema_error="",
        )

    def _save_raw_output(self, fault: dict, raw_output_str: str) -> Path:
        import hashlib
        key = f"{fault.get('type','')}_{fault.get('report_number','unknown')}"
        suffix = hashlib.md5(key.encode()).hexdigest()[:6]
        fname = f"raw_{suffix}_{int(time.time()*1000)}.json"
        out_path = _RAW_OUTPUT_DIR / fname
        out_path.write_text(raw_output_str, encoding="utf-8")
        return out_path
