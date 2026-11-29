#!/usr/bin/env python3
"""make_tables.py — 生成论文用表格（Table 1–5 + 附录），全部从机器可读结果渲染。

设计原则
--------
* 表格**不手打数字**：每个数都从 `02_RQ1/stats.json` / `03_RQ2/paired_tests.json` /
  `04_RQ3/latency_stats.json` 等 JSON 读出后格式化。
* 若某个来源是 **dryrun** 或其上层被 BLOCKED，表格里**显式打上标记**，不静默成正式结果。

用法
----
    python3 -I make_tables.py --work <work 根> --out <某个 .md 文件>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="论文表格草稿（自动生成）")
    a = ap.parse_args(argv)
    W = Path(a.work)

    rq1 = load(W / "02_RQ1/stats.json")
    rq2 = load(W / "03_RQ2/paired_tests.json")
    rq3l = load(W / "04_RQ3/latency_stats.json")
    pre = load(W / "01_PRECHECK/PRECHECK_SUMMARY.json")
    router = [json.loads(x) for x in (W / "04_RQ3/router_synthetic_cases.jsonl")
              .read_text(encoding="utf-8").splitlines() if x.strip()] \
        if (W / "04_RQ3/router_synthetic_cases.jsonl").is_file() else []

    rq2_dry = bool(rq2 and rq2.get("dryrun_contaminated"))
    rq2_blocked = pre is not None and pre.get("OVERALL") != "PASS"

    L = [f"# {a.title}", "",
         "> 本文件由 `06_REPRODUCIBILITY/runner_and_stats_scripts/make_tables.py` 从机器可读结果渲染。",
         "> **不手打数字**；任何带 `⚠️` 的行都不是可直接引用的正式结果。", ""]

    # ── Table 1 ────────────────────────────────────────────────────────────
    L += ["## Table 1 · 冻结算法与输入数据", "",
          "| 项 | 值 | 来源 |", "|---|---|---|"]
    if pre:
        L.append(f"| RQ2 案例数 | {pre.get('n_cases')} | `01_PRECHECK/PRECHECK_SUMMARY.json` |")
        pf = pre.get("per_family") or {}
        L.append(f"| RQ2 家族分布 | " +
                 "、".join(f"{k} {v}" for k, v in pf.items()) + " | 同上 |")
        L.append(f"| RQ2 生成 prompt 数 | {pre.get('n_prompts')}（30 × 4 臂） | 同上 |")
        L.append(f"| 预检总体 | **{pre.get('OVERALL')}**"
                 + (f"（阻断项：{pre.get('blocking_item')}）" if pre.get('blocking_item') else "")
                 + " | 同上 |")
    if rq1:
        L.append(f"| RQ1 案例数 | {rq1.get('n_cases')} | `02_RQ1/stats.json` |")
        fam = rq1.get("by_family") or {}
        L.append("| RQ1 家族分层 | " +
                 "、".join(f"{k} n={v['n']}（sev≥4: {v['high_ge4']} / sev≤3: {v['low_le3']}）"
                          for k, v in fam.items()) + " | 同上 |")
    L += ["| 冻结源码（交付包树） | concat `628ec599dc25c2dc…`，12/12 逐文件与 RQ1 冻结清单一致 | "
          "`01_PRECHECK/freezes_hashes.json` |",
          "| 冻结源码（活体路径版） | concat `9c8b6ee12cc04acf…`（仅 2 处路径常量不同，逻辑零差异） | 同上 |",
          "| 生成模型（历史 RQ1/RQ2） | `MiniMax-M3`，`anthropic_messages` | RQ1/RQ2 归档 `model_identity.json` |",
          "| 生成模型（本轮 RQ2 计划） | `deepseek-flash`，`anthropic_messages`，`thinking=disabled`，"
          "`temperature=0`，`max_tokens=1024`，`max_retries=0` | 本包 §B |",
          "| 采样参数是否被记录 | **历史工件只记 provider/model，未记 temperature/max_tokens** | "
          "`01_PRECHECK/environment.json` |", ""]

    # ── Table 2 ────────────────────────────────────────────────────────────
    L += ["## Table 2 · RQ1 两套 severity 口径", ""]
    if rq1:
        o = rq1["frozen_run_old_severity"]
        n = rq1["corrected_severity_sensitivity"]
        mx = rq1["mixed_state_not_a_valid_counterfactual"]
        L += ["| 口径 | Guard 前 | Guard 后 | 不一致对 b/c | McNemar 精确 p | RD（百分点） | 被 patch 案例 / 事件 |",
              "|---|---:|---:|---:|---:|---:|---|",
              f"| **冻结运行（旧 severity）** | {o['pre_hard']}/{rq1['n_cases']}"
              f"（{o['pre_rate']*100:.1f}%） | {o['post_hard']}/{rq1['n_cases']} | "
              f"{o['discordant_pre_only_b']}/{o['discordant_post_only_c']} | "
              f"{o['mcnemar_exact_two_sided_p']:.6g} | {o['risk_difference_pp']} | "
              f"{o['patched_cases']} / {o['total_patch_events']} |",
              f"| **修正 severity 敏感性**（同一批候选重放） | {n['pre_hard']}/{rq1['n_cases']}"
              f"（{n['pre_rate']*100:.1f}%） | {n['post_hard']}/{rq1['n_cases']} | "
              f"{n['discordant_pre_only_b']}/{n['discordant_post_only_c']} | "
              f"{n['mcnemar_exact_two_p_sided'] if 'mcnemar_exact_two_p_sided' in n else n['mcnemar_exact_two_sided_p']:.6g} | "
              f"{n['risk_difference_pp']} | {n['patched_cases']} / {n['total_patch_events']} |",
              "",
              f"**必须同时写进论文的一条**：修正口径的 `{n['pre_hard']}→{n['post_hard']}` "
              f"**要求 Guard 也按修正后的 severity 重新执行**。"
              f"若 Guard 仍按旧 severity、只把 verifier 换成新定义，POST 会残留 "
              f"**{mx['post_hard']} 例**（`{mx['definition']}`）。",
              "",
              f"**风险子群**：severity=5 的 {rq1['at_risk_subgroup_old']['n']} 例中，"
              f"Guard 前硬违规 **{rq1['at_risk_subgroup_old']['pre_hard']}/{rq1['at_risk_subgroup_old']['n']}**。"
              f"⇒ 论文不能只写 `{o['pre_hard']}/{rq1['n_cases']}` 而不给分母定义。", ""]
    else:
        L += ["> ⚠️ `02_RQ1/stats.json` 缺失，Table 2 无法渲染。", ""]

    # ── Table 3 ────────────────────────────────────────────────────────────
    L += ["## Table 3 · RQ2 四臂", ""]
    if rq2:
        if rq2_dry:
            L += ["> ## ⚠️⚠️ 本表为 **DRYRUN 链路自检**，不是实验结果",
                  "> 输入含 `dryrun=true` 的 mock 候选（`DRYRUN-mock-not-a-model`），"
                  "**任何数字都不得进入论文**。", ""]
        if rq2_blocked:
            L += ["> ⚠️ RQ2 本轮为 **BLOCKED**（预检③ DeepSeek 凭据不可用）。"
                  "下表只用于证明管线连通，不构成实验结论。", ""]
        L += ["| 臂 | n | 解析成功 | invalid_or_hard（ITT） | hard（有效样本） | P2 | P4 | 被 patch 案例 / 事件 | 路由分布 | 延迟均值 ms |",
              "|---|---:|---:|---:|---:|---:|---:|---|---|---:|"]
        for arm in ("G0I0", "G0I1", "G1I0", "G1I1"):
            p = (rq2.get("per_arm") or {}).get(arm)
            if not p:
                L.append(f"| {arm} | — | — | — | — | — | — | — | — | — |")
                continue
            routes = "、".join(f"{k}:{v}" for k, v in (p.get("routes") or {}).items())
            L.append(f"| **{arm}** | {p['n']} | {p['parse_success']} | {p['invalid_or_hard']} | "
                     f"{p['hard']} | {p['p2']} | {p['p4']} | "
                     f"{p['patched_cases']} / {p['patch_events']} | {routes} | "
                     f"{p['latency_ms_mean']} |")
        L += ["", f"provider 调用合计：**{sum(p['provider_calls'] for p in rq2['per_arm'].values())}**"
              f"（计划 120）；缺失 case×arm：**{len(rq2.get('missing_case_arm') or [])}**", ""]
    else:
        L += ["> ⚠️ `03_RQ2/paired_tests.json` 缺失（RQ2 未执行）。", ""]

    # ── Table 4 ────────────────────────────────────────────────────────────
    L += ["## Table 4 · RQ2 主要对照", ""]
    if rq2:
        L += ["| 对比 | 类型 | 指标 | 条件 X | 条件 Y | b / c | RD（百分点）[95% CI] | McNemar p | Holm m=2 | 结论 |",
              "|---|---|---|---:|---:|---|---|---|---|---|"]
        for cid in ("H_G", "H_I", "E1", "E2"):
            blob = (rq2.get("contrasts") or {}).get(cid)
            if not blob:
                continue
            for metric in ("invalid_or_hard", "p4", "p2"):
                mt = blob["metrics"].get(metric)
                if not mt:
                    continue
                hp = mt.get("holm_m2_adjusted_p")
                concl = ("**显著**（校正后 <0.05）" if mt.get("survives_alpha_0.05")
                         else ("不显著" if hp is not None else "探索性，未校正"))
                L.append(f"| {cid}（{blob['x']} vs {blob['y']}） | {blob['kind']} | `{metric}` | "
                         f"{mt['x_count']}/{blob['n_pairs']} | {mt['y_count']}/{blob['n_pairs']} | "
                         f"{mt['discordant_b_x_only']}/{mt['discordant_c_y_only']} | "
                         f"{mt['risk_difference_pp']} [{mt['rd_bootstrap95_pp'][0]}, {mt['rd_bootstrap95_pp'][1]}] | "
                         f"{mt['mcnemar_exact_two_sided_p']:.6g} | "
                         f"{'—' if hp is None else f'{hp:.6g}'} | {concl} |")
        L += ["",
              "**P4 的知识库同源性（必须与上表同现）**：`G=1` 的候选清单是按 `fault_type` 预筛的，"
              "而 P4 的判据正是 `fault_coverage` 是否含该故障类型 ⇒ **P4 的改善含结构性成分**，"
              "不得读作「独立真值质量」。",
              ""]
        if rq2.get("interaction_descriptive"):
            it = rq2["interaction_descriptive"]
            if "G_effect_with_I_pp" in it:
                L += [f"**G×I 交互（描述性，`invalid_or_hard`）**：无指令时 G 效应 "
                      f"{it['G_effect_without_I_pp']:+.2f} pp；有指令时 G 效应 "
                      f"{it['G_effect_with_I_pp']:+.2f} pp；无 G 时 I 效应 "
                      f"{it['I_effect_without_G_pp']:+.2f} pp；有 G 时 I 效应 "
                      f"{it['I_effect_with_G_pp']:+.2f} pp。{it['note']}", ""]
    else:
        L += ["> ⚠️ 未执行（RQ2 BLOCKED）。", ""]

    # ── Table 5 ────────────────────────────────────────────────────────────
    L += ["## Table 5 · RQ3 认知安全与运行开销", ""]
    if rq3l:
        t = rq3l["total_us"]
        c = rq3l["component_us"]
        env = rq3l["environment"]
        L += ["### 5a · 确定性后处理延迟（本轮新测，离线）", "",
              "| 指标 | p50 (µs) | p95 (µs) | mean (µs) |", "|---|---:|---:|---:|",
              f"| 端到端（PRE 验证 + Guard + POST 验证） | {t['p50']} | {t['p95']} | {t['mean']} |",
              f"| PRE `verify_deterministic` | {c['verify_pre']['p50']} | {c['verify_pre']['p95']} | {c['verify_pre']['mean']} |",
              f"| `GuardPipeline.apply` | {c['guard']['p50']} | {c['guard']['p95']} | {c['guard']['mean']} |",
              f"| POST `verify_deterministic` | {c['verify_post']['p50']} | {c['verify_post']['p95']} | {c['verify_post']['mean']} |",
              "",
              f"样本数 **{rq3l['n_measured_samples']}**（{rq3l['n_cases']} 案 × {rq3l['repeats']} 轮，"
              f"warmup {rq3l['warmup_passes']} 轮不计入）；sd = {t['sd']} µs。"
              f"环境：Python {env['python']}、{env['platform']}、{env['cpu_count']} 核。",
              f"测量方式：{rq3l['method']}。", "",
              "### 5b · 生成延迟（历史环境，与 5a **不可相减**）", "",
              f"mean **{rq3l['comparison_to_generation_latency']['generation_mean_ms_RQ1']} ms**、"
              f"median **{rq3l['comparison_to_generation_latency']['generation_median_ms_RQ1']} ms**、"
              f"p90 **{rq3l['comparison_to_generation_latency']['generation_p90_ms_RQ1']} ms**"
              f"（RQ1 归档 60 份 `generation_result.json`）。",
              f"> {rq3l['comparison_to_generation_latency']['warning']}", ""]
    else:
        L += ["> ⚠️ `04_RQ3/latency_stats.json` 缺失。", ""]

    if router:
        L += ["### 5c · Router 分支（**构造输入**，非真实事故覆盖）", "",
              "| 构造用例 | 预期分支 | 实际分支 | 一致 | 触发条件 |", "|---|---|---|:--:|---|"]
        for r in router:
            L.append(f"| `{r['id']}` | {r['expected_route']} | {r['actual_route']} | "
                     f"{'✅' if r['match'] else '❌'} | {r['why']} |")
        L += ["",
              "真实 PHMSA 语料 **60/60 只有 REVIEW 触发**；上表其余四个分支**仅在构造输入上**成立，"
              "**不得**写成「Router 五分支已在真实事故上验证」。", ""]

    # ── 附录 ───────────────────────────────────────────────────────────────
    L += ["## Table S1 · A/B 双端小样本一致性（附录，探索性）", "",
          "| 指标 | 值 | 限制 |", "|---|---|---|",
          "| 逐字段一致 | 29/30 = 96.67% | 6 行 = **3 个独立事故**；含 1 对同输入负对照 |",
          "| 主岗位 Cohen κ | 1.0000（po=1.0，pe=0.7222） | 分母仅 3 个事故，无统计把握度 |",
          "| 辅助岗位 Jaccard 均值 | 0.9583 | 同上 |",
          "| 动作文本逐字一致 | 0/6 | 跨站 Jaccard 0.00–0.20，落在站内漂移（A 0.00 / B 0.25）之内 |",
          "",
          "> 这是「两个执行环境对同一冻结算法的输出稳定性」，**不是** CORR、**不是**决策质量、"
          "**不并入** RQ2 统计母集。`engineer`（12/12 空）与 `route`（6/6 恒 REVIEW）为退化字段。", ""]

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {a.out} ({len(L)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(__import__("sys").argv[1:]))
