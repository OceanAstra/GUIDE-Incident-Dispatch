"""
Constitution AI - LLM Self-Critique 版本的判断器
每条原则由 LLM 根据 rubric 独立评判，输出 verdict + reasoning
当 LLM 不可用或超时（>10s）时，降级到 rules_fallback.py 的规则版本
"""
import json
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from functools import partial
from LLM调用层.providers.registry import get_llm_client

# LLM 判断超时时间（秒），超时则降级到规则版本
LLM_TIMEOUT = 90

# ── 每条原则的 rubric（LLM 评判标准）────────────────────────────
# 这些文本描述了"什么样的派工方案算 PASS"
PRINCIPLE_RUBRICS = {
    "P1": {
        "name": "工艺安全",
        "description": "检查派工方案是否违反工艺安全约束",
        "rubric": """评估派工方案是否满足以下工艺安全要求：
1. 当 pressure_ratio ≥ 0.85（高压运行）时，是否派出了阴极保护工程师（OCC_001）
2. 当故障机制包含"应力腐蚀"、"疲劳裂纹"、"焊接缺陷"（FFS触发）时，是否派出了应力分析工程师（OCC_014）
3. 当派出焊接工程师（OCC_008 或 OCC_009）时，是否同时派出了试压工程师（OCC_037）
4. 禁带压作业是否有对应的安全保障措施

如果以上任一条件未满足，则 FAIL。""",
    },
    "P2": {
        "name": "应急响应",
        "description": "检查严重故障是否按要求升级",
        "rubric": """评估派工方案是否满足应急响应要求：
1. 当 severity ≥ 4（严重/危急故障）时，escalation 字段是否标注了升级
2. 当 severity = 5（危急故障）时，是否派出了现场应急指挥（OCC_029）和应急工程师（OCC_030）
3. 危急故障是否启动了应急预案

如果以上任一条件未满足，则 FAIL。""",
    },
    "P3": {
        "name": "资质合规",
        "description": "检查派工方案是否有岗位空缺",
        "rubric": """评估派工方案是否满足资质合规要求：
1. primary（主岗）字段是否有值，不能为空
2. 派出岗位是否在 KB 中有对应记录（有效 OCC ID）

如果 primary 为空，则 FAIL。""",
    },
    "P4": {
        "name": "能力匹配",
        "description": "检查派出岗位的能力是否覆盖当前故障类型",
        "rubric": """评估派出岗位的能力是否匹配当前故障：
1. 主岗（primary）和辅助岗（support）的 fault_coverage 是否包含当前故障类型
2. 岗位技能矩阵是否覆盖故障所需的 CAP 能力
3. 是否派出了具备对应资质认证的岗位

如果主岗的 fault_coverage 不包含当前故障类型，则 FAIL。""",
    },
    "P5": {
        "name": "优先级",
        "description": "检查严重故障是否派出了应急班组",
        "rubric": """评估班组选型是否满足优先级要求：
1. 当 severity ≥ 4（严重/危急故障）时，crew 是否为 CREW_EMERGENCY（应急班组）
2. 应急班组配置是否符合故障严重度

如果严重故障未派应急班组，则 FAIL。""",
    },
    "P6": {
        "name": "历史经验",
        "description": "检查派工方案是否与历史经验一致",
        "rubric": """评估派工方案是否合理参考了历史经验：
1. 对于新工单（无历史），高置信度（>0.9）是否合理
2. 如果有历史参考同类故障，历史采纳率是否 >= 60%
3. 当前派工方案是否与相似历史案例一致

如果新工单无历史但置信度极高(>0.9)且无合理解释，则 FAIL。""",
    },
}

SYSTEM_PROMPT = """你是一个油气管道派工合规审核专家（Constitutional Reviewer）。

【你的任务】
审核派工方案是否满足给定原则的合规要求。

【工作原理】
1. 你会收到：原则名称、评判标准（rubric）、派工详情、故障上下文
2. 你的职责是严格按照 rubric 评判，不能灵活发挥
3. 输出结构化结果：PASS / FAIL + 理由

【输出格式】纯 JSON：
{
  "verdict": "PASS" | "FAIL",
  "reasoning": "你的评判理由，2-3句话",
  "violations": ["具体违反的条款1", "具体违反的条款2"]  // FAIL时填写
}

【重要】
- 严格按 rubric 评判，不要加入 rubric 中没有的额外要求
- 如果所有条款都满足，输出 PASS
- reasoning 要具体，引用实际数据（如 pressure_ratio 具体值、severity 具体值）"""


def _build_prompt(principle_id: str, dispatch: dict, fault: dict) -> str:
    """构建单原则评判 prompt"""
    sev_labels = {1: "轻微", 2: "一般", 3: "较重", 4: "严重", 5: "危急"}
    rubric = PRINCIPLE_RUBRICS.get(principle_id, {})

    fault_type_map = {
        "FAULT_LEAK": "泄漏", "FAULT_RUPTURE": "破裂",
        "FAULT_HIT": "第三方破坏", "FAULT_GSPT": "危险物质释放",
        "FAULT_EQUIP": "设备故障",
    }

    lines = [
        f"## 原则 [{principle_id}] {rubric.get('name', '')}",
        f"评判标准：\n{rubric.get('rubric', '')}",
        "",
        "## 故障上下文",
        f"- 故障类型: {fault_type_map.get(fault.get('type', ''), fault.get('type', ''))}",
        f"- 严重度: {fault.get('severity', 0)}级（{sev_labels.get(fault.get('severity', 0), '')}）",
        f"- 压力比: {fault.get('pressure_ratio', 0):.2f}",
        f"- 机制: {fault.get('mechanism', '')}",
        f"- 是否有FFS触发: {'是' if fault.get('has_ffs_trigger') else '否'}",
        "",
        "## 派工方案详情",
        f"- primary: {dispatch.get('primary', '（空）')}",
        f"- primary_name: {dispatch.get('primary_name', '')}",
        f"- support: {dispatch.get('support', [])}",
        f"- crew: {dispatch.get('crew', '')}",
        f"- engineer: {dispatch.get('engineer', '')}",
        f"- escalation: {dispatch.get('escalation', '（未标注）')}",
        f"- pressure_ban: {dispatch.get('pressure_ban', False)}",
        f"- confidence: {dispatch.get('confidence', 0):.0%}",
        f"- recall_source: {dispatch.get('recall_source', 'new')}",
    ]

    # P4 专属：注入主岗的 fault_coverage（让 LLM 依据真实 KB 数据判断）
    if principle_id == "P4":
        primary_id = dispatch.get("primary", "")
        if primary_id:
            try:
                from pathlib import Path
                kb_path = Path("/root/autodl-tmp/nie-agent-work/KB/occupations_kb.json")
                if kb_path.exists():
                    import json
                    with open(kb_path, "r", encoding="utf-8") as f:
                        kb = json.load(f)
                    occ_map = {o["id"]: o for o in kb.get("occupations", [])}
                    occ = occ_map.get(primary_id, {})
                    fc = occ.get("fault_coverage", [])
                    if fc:
                        # 转成中文标签，便于LLM直接比对语义
                        fc_labels = [fault_type_map.get(ft, ft) for ft in fc]
                        current_label = fault_type_map.get(fault.get("type", ""), fault.get("type", ""))
                        lines.append("")
                        lines.append(f"【P4补充信息】主岗 {primary_id}({occ.get('title_cn', '')}) 的 fault_coverage: {', '.join(fc_labels)}")
                        lines.append(f"  → 当前故障: {current_label}（代码: {fault.get('type', '')}）")
            except Exception:
                pass

    lines.append("")
    lines.append("请按上述评判标准审核，输出 JSON：")
    return "\n".join(lines)


def judge_principle(principle_id: str, dispatch: dict, fault: dict,
                    llm_client=None) -> dict:
    """
    用 LLM 评判单条原则（已废弃，建议用 judge_all_principles 批量调用）
    保留仅用于调试或单原则重判场景。
    """
    if llm_client is None:
        try:
            llm_client = get_llm_client()
        except Exception:
            return None  # 降级信号

    rubric = PRINCIPLE_RUBRICS.get(principle_id)
    if not rubric:
        return {"verdict": "PASS", "reasoning": f"未知原则 {principle_id}", "violations": []}

    prompt = _build_prompt(principle_id, dispatch, fault)

    try:
        raw = llm_client.complete_json(
            prompt=prompt,
            system=SYSTEM_PROMPT,
            temperature=0.1,
            max_tokens=384,
            model="claude-haiku-3-5-20250620",
        )
        verdict = raw.get("verdict", "FAIL").upper()
        if verdict not in ("PASS", "FAIL"):
            verdict = "FAIL"
        return {
            "verdict": verdict,
            "reasoning": raw.get("reasoning", ""),
            "violations": raw.get("violations", []),
        }
    except Exception:
        return None  # LLM 失败，降级信号


# ── 批量调用版本（替代串行6次调用）────────────────────────────

BATCH_SYSTEM_PROMPT = """你是一个油气管道派工合规审核专家（Constitutional Reviewer）。

【你的任务】
同时审核派工方案是否满足以下 6 条原则的合规要求。

【6条原则】
P1 工艺安全: pressure_ratio≥0.85时需OCC_001；FFS触发需OCC_014；焊接需OCC_037
P2 应急响应: severity≥4需标注升级；severity=5需OCC_029+OCC_030
P3 资质合规: primary不能为空
P4 能力匹配: 主岗 fault_coverage 必须包含当前故障类型
P5 优先级: severity≥4需CREW_EMERGENCY
P6 历史经验: 新工单高置信(>0.9)需有依据；历史采纳率<60%需复核

【故障上下文】
故障类型: {fault_type}，严重度: {severity}级（{sev_label}），压力比: {pressure_ratio:.2f}，机制: {mechanism}

【派工方案】
primary: {primary}，support: {support}，crew: {crew}，escalation: {escalation}，confidence: {confidence:.0%}

【输出格式】纯 JSON，数组格式：
[
  {{"principle": "P1", "verdict": "PASS|FAIL", "reasoning": "原因", "violations": []}},
  {{"principle": "P2", "verdict": "PASS|FAIL", "reasoning": "原因", "violations": []}},
  ...共6条
]"""


def _batch_call_llm(dispatch: dict, fault: dict, llm_client) -> list:
    """单次 LLM 调用，批量获取 6 条原则判断结果"""
    sev_labels = {1: "轻微", 2: "一般", 3: "较重", 4: "严重", 5: "危急"}
    fault_type_map = {
        "FAULT_LEAK": "泄漏", "FAULT_RUPTURE": "破裂",
        "FAULT_HIT": "第三方破坏", "FAULT_GSPT": "危险物质释放",
        "FAULT_EQUIP": "设备故障",
    }

    ft = fault.get("type", "")
    sev = fault.get("severity", 0)

    prompt = BATCH_SYSTEM_PROMPT.format(
        fault_type=fault_type_map.get(ft, ft),
        severity=sev,
        sev_label=sev_labels.get(sev, ""),
        pressure_ratio=fault.get("pressure_ratio", 0),
        mechanism=fault.get("mechanism", ""),
        primary=dispatch.get("primary", "（空）"),
        support=", ".join(dispatch.get("support", [])) or "无",
        crew=dispatch.get("crew", ""),
        escalation=dispatch.get("escalation", "（未标注）"),
        confidence=dispatch.get("confidence", 0),
    )

    raw = llm_client.complete_json(
        prompt=prompt,
        system="你是一个油气管道派工合规审核专家，输出纯JSON数组。",
        temperature=0.1,
        max_tokens=1024,
        model="claude-haiku-3-5-20250620",  # 用轻量模型加速 Constitution 判断
    )
    return raw


def judge_all_principles(dispatch: dict, fault: dict,
                         llm_client=None) -> dict:
    """
    用一次 LLM 批量调用评判全部 P1-P6 原则（替代串行6次调用）
    超时 >10s 或失败 → 返回 None 触发规则版本降级
    """
    if llm_client is None:
        try:
            llm_client = get_llm_client()
        except Exception:
            return None

    try:
        # 用线程池包装，10s 超时
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_batch_call_llm, dispatch, fault, llm_client)
            raw_list = future.result(timeout=LLM_TIMEOUT)
    except (FuturesTimeoutError, Exception):
        return None  # 超时或失败，降级

    if not isinstance(raw_list, list):
        return None

    results = {}
    failed = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        pid = item.get("principle", "")
        if pid not in PRINCIPLE_RUBRICS:
            continue
        verdict = item.get("verdict", "FAIL").upper()
        if verdict not in ("PASS", "FAIL"):
            verdict = "FAIL"
        results[pid] = {
            "name": PRINCIPLE_RUBRICS[pid]["name"],
            "verdict": verdict,
            "reasoning": item.get("reasoning", ""),
            "violations": item.get("violations", []),
        }
        if verdict == "FAIL":
            failed.append(pid)

    return {
        "overall": "PASS" if not failed else "FAIL",
        "failed": failed,
        "details": results,
    }
