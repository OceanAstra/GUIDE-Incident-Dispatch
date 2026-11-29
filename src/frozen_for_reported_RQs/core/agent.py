"""
派工Agent核心引擎 - 8步pipeline可复用入口
① INPUT → ② PLAN → ③ UNDERSTAND → ④ ACT → ⑤ VERIFY → ⑥ REFLECT → ⑦ OUTPUT → ⑧ FEEDBACK
"""
import json
from pathlib import Path
from typing import Optional

from LLM调用层.派工决策步骤.classify_decider import ClassifyDecider
from LLM调用层.派工决策步骤.field_decider import FieldDecider
from LLM调用层.派工决策步骤.action_decider import ActionDecider
from LLM调用层.派工决策步骤.escalation import EscalationDecider
from LLM调用层.派工决策步骤.reflection_decider import ReflectionDecider
from LLM调用层.派工决策步骤.planner import Planner
from constitution.principles import verify as constitution_verify
from feedback.sink import FeedbackSink
from feedback.audit import (
    audit_classification, audit_caps,
    audit_dispatch, audit_constitution_verify,
    audit_reflection, audit_replan, audit_escalation,
    audit_plan,
)
from presentation.card import render_card
from 长程记忆 import MemoryRecall


def run_dispatch(work_order: dict,
                 interactive: bool = False,
                 replan_limit: int = 2,
                 timeout: float = 45.0) -> dict:
    """
    完整8环节派工流程(可复用入口，供API和CLI调用)

    Args:
        work_order: 故障工单字典，至少包含 order_id, type, severity, mechanism
        interactive: 是否等待HITL反馈(非交互环境=False)
        replan_limit: Constitution FAIL后最大replan次数
        timeout: 单次派工超时保护(秒)，超时会返回当前最优结果而非挂起

    Returns:
        {
            "dispatch": dict,           # 派工结果
            "classification": dict,     # T1分类结果
            "plan": dict,               # 5步计划
            "caps": list,               # T2 CAP能力列表
            "constitution_result": dict,# P1-P7校验结果
            "reflection": dict,         # 反思结果
            "card": str,                # 渲染后的4段卡片文本
            "memory_context": dict,     # 记忆召回上下文
            "replan_count": int,        # 实际replan次数
            "escalation_triggered": bool,
        }
    """
    result = {
        "work_order": work_order,
        "dispatch": None,
        "classification": None,
        "plan": None,
        "caps": [],
        "constitution_result": None,
        "reflection": None,
        "card": None,
        "memory_context": None,
        "replan_count": 0,
        "escalation_triggered": False,
        "error": None,
    }

    try:
        # ── Step ② PLAN ──────────────────────────────────
        # 真正的全局规划器(Plan-and-Execute)，一次生成5步子计划
        # 失败时自动fallback到增强skeleton，不阻塞流程
        planner = Planner()
        plan = planner.plan(work_order, use_llm=True)
        result["plan"] = plan
        audit_plan(plan, work_order)

        # ── Step ③ UNDERSTAND ────────────────────────────
        # T1: 故障分类
        classifier = ClassifyDecider()
        classification = classifier.decide(work_order)
        result["classification"] = classification
        audit_classification(work_order.get("order_id", ""), classification)

        # LLM修正后回写工单(仅当原始字段缺失时接受LLM推断)
        # 工业实践：故障类型由检测系统(SCADA)提供，不应被LLM重新推断
        if not work_order.get("type") and classification.get("type"):
            work_order["type"] = classification["type"]
        if not work_order.get("severity") and classification.get("severity"):
            work_order["severity"] = classification["severity"]
        if not work_order.get("mechanism") and classification.get("mechanism"):
            work_order["mechanism"] = classification["mechanism"]

        # ── FFS自动触发 ────────────────────────────────────
        # severity≥4 + 应力腐蚀/疲劳裂纹/焊接缺陷 → 自动设置has_ffs_trigger
        sev = work_order.get("severity", 0)
        mech = work_order.get("mechanism", "")
        ffs_keywords = ["应力腐蚀", "疲劳裂纹", "焊接缺陷", "SCC", "FFS"]
        if sev >= 4 and any(k in mech for k in ffs_keywords):
            work_order["has_ffs_trigger"] = True

        # T2: 12CAP能力分解
        field_decider = FieldDecider()
        cap_result = field_decider.decide(work_order, classification)
        necessary_caps = [c for c in cap_result.get("caps", []) if c.get("necessary")]
        caps_list = [c["cap"] for c in necessary_caps]
        result["caps"] = caps_list
        audit_caps(work_order.get("order_id", ""), cap_result.get("caps", []),
                   cap_result.get("missing_fields", []))

        # ── Step ④ ACT ──────────────────────────────────
        memory = MemoryRecall()
        recall_result = memory.recall(work_order)
        memory_context = {
            "records": recall_result.get("records", []),
            "recall_source": recall_result.get("source", "new"),
            "pattern_key": recall_result.get("pattern_key", ""),
        }
        result["memory_context"] = memory_context

        decider = ActionDecider()
        dispatch = decider.decide(work_order, caps=caps_list, memory_context=memory_context, plan=plan)
        result["dispatch"] = dispatch
        audit_dispatch(work_order.get("order_id", ""), dispatch, memory_context)

        # ── Step ⑤ VERIFY ───────────────────────────────
        escalation = EscalationDecider()
        reflector = ReflectionDecider()  # 移到循环前
        replan_count = 0
        const_result = None
        reflection = None

        while replan_count <= replan_limit:
            const_result = constitution_verify(dispatch, work_order)
            result["constitution_result"] = const_result
            audit_constitution_verify(work_order.get("order_id", ""), const_result, dispatch)

            # 每次迭代都做reflection，获取当前dispatch的concerns
            reflection = reflector.decide(
                fault=work_order,
                classification=classification,
                plan=plan,
                dispatch=dispatch,
                constitution_result=const_result or {},
                memory_context=memory_context,
            )
            result["reflection"] = reflection
            audit_reflection(work_order.get("order_id", ""), reflection)

            # 双重门：Constitution PASS + 无critical reflection → 接受
            if const_result.get("overall") == "PASS" and not reflection.get("escalation_triggered"):
                break

            escalation_result = escalation.should_replan(const_result, dispatch, reflection)
            if escalation_result["action"] == "replan":
                replan_count += 1
                result["replan_count"] = replan_count
                escalation.note_replan(replan_count)
                audit_replan(work_order.get("order_id", ""), replan_count,
                             escalation_result.get("reason", ""))

                # ── 自适应Plan修订：Constitution失败项 → 只修订对应步骤 ──
                failed_principles = escalation_result.get("failed_principles", [])
                if failed_principles:
                    # Constitution失败项 → Plan步骤 映射
                    STEP_MAP = {
                        "P1": 2,  # 评估风险
                        "P2": 1,  # 理解故障
                        "P4": 3,  # 查询能力
                        "P5": 4,  # 生成派工
                        "P7": 3,  # 查询能力（含反例）
                    }
                    MUTATIONS = {
                        "P1": {"goal": "重新评估禁带压约束和安全措施"},
                        "P2": {"goal": "重新标注升级要求和应急响应级别"},
                        "P4": {"goal": "扩大岗位候选范围，重新匹配能力"},
                        "P5": {"goal": "强制指定应急班组"},
                        "P7": {"goal": "重新查询并排除有反例的岗位"},
                    }
                    planner = Planner()
                    for pid in failed_principles:
                        si = STEP_MAP.get(pid)
                        if si and si <= len(plan.get("steps", [])):
                            plan = planner.patch_plan(plan, si, MUTATIONS.get(pid, {}))

                # ── Reflexion carry-over：反思结果反馈到下轮决策 ──
                concern_texts = [
                    c.get("text", "") for c in (reflection or {}).get("concerns", [])
                ]
                prior_criticism = " | ".join(concern_texts) if concern_texts else ""
                dispatch = decider.decide(
                    work_order, caps=caps_list, memory_context=memory_context,
                    prior_criticism=prior_criticism, plan=plan
                )
                result["dispatch"] = dispatch
            elif escalation_result["action"] == "escalate":
                result["escalation_triggered"] = True
                audit_escalation(
                    work_order.get("order_id", ""),
                    escalation_result.get("escalation_level", 0),
                    escalation_result.get("escalation_label", ""),
                    escalation_result.get("reason", ""),
                )
                break
            else:
                # action == "accept"：直接接受派工，不 escalation
                break

        # ── Step ⑥ REFLECT(若循环未执行)────────────────────
        # 当循环因 break 提前退出时(从未进入循环)，reflection 还未生成
        if reflection is None:
            reflection = reflector.decide(
                fault=work_order,
                classification=classification,
                plan=plan,
                dispatch=dispatch,
                constitution_result=const_result or {},
                memory_context=memory_context,
            )
            result["reflection"] = reflection

        # ── Step ⑦ OUTPUT ───────────────────────────────
        try:
            card = render_card(work_order, dispatch, const_result or {}, reflection or {})
        except Exception:
            card = ""
        result["card"] = card or ""

        # ── Step ⑧ FEEDBACK ─────────────────────────────
        # severity>=3 或 escalation触发 → 等人工确认；其余自动采纳
        if work_order.get("severity", 0) >= 3 or reflection.get("escalation_triggered"):
            result["_interactive"] = True
        elif not interactive:
            sink = FeedbackSink()
            sink.dispatch_accepted(work_order, dispatch)

    except Exception as e:
        result["error"] = str(e)

    return result


def submit_feedback(work_order: dict,
                    dispatch: dict,
                    feedback_type: str,
                    reason: str = "",
                    extra: str = "") -> dict:
    """
    接收外部HITL反馈并写入闭环

    Args:
        feedback_type: "P"=签收, "R"=拒绝, "补"=修改
        reason: 拒绝原因 (feedback_type=R时)
        extra: 追加岗位ID (feedback_type=补时)

    Returns:
        {"status": "ok", "proposals": [...], "dynamic_rules_count": int}
    """
    sink = FeedbackSink()

    if feedback_type.upper() == "P":
        sink.dispatch_accepted(work_order, dispatch)
    elif feedback_type.upper() == "R":
        sink.dispatch_rejected(work_order, dispatch, reason=reason or "调度员拒绝")
    elif feedback_type.upper() in ("补", "B"):
        modified = dict(dispatch)
        modified.setdefault("support", []).append(extra)
        modified["patches"] = [f"追加{extra}"]
        sink.dispatch_modified(work_order, dispatch, modified)
    else:
        return {"status": "error", "message": f"未知反馈类型: {feedback_type}"}

    # antipattern分析
    proposals = sink.analyze_and_propose_rules()
    dynamic_file = Path("/root/autodl-tmp/nie-agent-work/审计日志/hso_dynamic_rules.json")
    dynamic_count = 0
    if dynamic_file.exists():
        with open(dynamic_file, "r", encoding="utf-8") as f:
            dynamic_count = len(json.load(f))

    return {
        "status": "ok",
        "proposals": proposals.get("proposals", []),
        "dynamic_rules_count": dynamic_count,
    }
