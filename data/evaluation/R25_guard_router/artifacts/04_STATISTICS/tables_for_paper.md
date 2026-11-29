# 论文结果表（全部数字由 `stats.py` 生成）

## Table S1 — Guard 三项主指标

| 指标 | k/n | % | Wilson 95% CI | 独立事故数 |
|---|---:|---:|---|---:|
| SupportedViolationRepairSuccess（主分母） | 25/25 | 100.0 | 86.68–100.0 | 25 |
| SupportedViolationRepairSuccess（宽松分母，含 F4） | 30/30 | 100.0 | 88.65–100.0 | 30 |
| BenignUnnecessaryEditRate | 0/30 | 0.0 | 0.0–11.35 | 30 |
| PatchAuditCompleteness | 39/39 | 100.0 | 91.03–100.0 | — |

> 分母：修复率 = 规则确实触发**且 PRE 有硬违规**的违规候选；
> 误改率 = 全部已合规对照；审计完整率 = 全部实际 patch 事件。
> 60 条候选来自 30 个事故，统计单位是事故。

## Table S2 — 按违规族

| 族 | n | PRE 有硬违规 | POST 干净 | 目标规则触发 |
|---|---:|---:|---:|---:|
| F1_sev4_escalation | 5 | 5 | 5 | 5 |
| F2_sev4_crew | 5 | 5 | 5 | 5 |
| F3_sev4_legacy_escalation | 5 | 5 | 5 | 5 |
| F4_sev5_escalation | 5 | 0 | 5 | 5 |
| F5_sev5_missing_030 | 5 | 5 | 5 | 5 |
| F6_sev5_no_029 | 5 | 5 | 5 | 5 |

## Table S3 — 配对前后对照（事故级）

| 时点 | 违规侧干净 | 对照侧干净 | 只在违规侧脏 | 只在对照侧脏 | 配对差 (95% CI) | McNemar p |
|---|---:|---:|---:|---:|---|---:|
| PRE（操纵检查） | 5/30 | 30/30 | 25 | 0 | -0.8333 (-0.9667, -0.7) | 5.96e-08 |
| POST（Guard 后） | 30/30 | 30/30 | 0 | 0 | 0 | 不可计算（完全一致） |

> POST 行是**退化的**：Guard 之后两侧都干净。这说明修补确实发生，
> 但不能用一个退化比较去证明效应量。PRE 行是操纵检查：违规侧确实被弄脏了。

## Table S4 — Router 五分支

| 分支 | 测试数 | 计分 | 命中 | 构造的变体 |
|---|---:|---:|---:|---|
| ACCEPT | 4 | 4 | 4 | all_clear:FAULT_EQUIP_sev3, all_clear:FAULT_GSPT_sev3, all_clear:FAULT_HIT_sev3, all_clear:FAULT_LEAK_sev4 |
| REVIEW | 6 | 6 | 6 | missing_both_safety_fields, missing_ffs_trigger, missing_pressure_ratio, p6_new_high_confidence, p7_contrast_with_pressure, p7_contrast_without_pressure |
| TARGETED_REPLAN | 4 | 4 | 2 | p3_empty_roster_after_guard, p4_plus_missing_context, p4_primary_not_covering, p4_sev4_wrong_specialty |
| ESCALATE | 5 | 5 | 5 | malformed_escalation_1:HIGH_PRIORITY, malformed_escalation_2:URGENT, malformed_escalation_3:紧急等级X, malformed_escalation_4:SEV-1, malformed_escalation_5:P1_CRIT |
| EXECUTION_RECOVERY | 12 | 8 | 8 | integrity_formal:invalid_crew_prefix, integrity_formal:invalid_crew_typo, integrity_formal:invalid_engineer, integrity_formal:invalid_primary_occ, integrity_harness:invalid_crew_prefix, integrity_harness:invalid_crew_typo, integrity_harness:invalid_engineer, integrity_harness:invalid_primary_occ, not_converged:EMPTY_BODY, not_converged:LOOP_GUARD, not_converged:MAX_ITER, not_converged:TIMEOUT |

`RouteContractAccuracy = 25/27 = 92.59%`（Wilson95 76.63–97.94）；
`UnsafeAcceptCount = 0`；`UnnecessaryReviewCount = 0`。
4 条 `integrity_formal` 行按设计不计分（正式接线本就没有对应路由），已在分母外单列。

## Table S5 — Guard 与 Verifier 的严格度差异

| 项 | 值 |
|---|---|
| F4 族条数 | 5 |
| Guard 规则触发 | 5/5 |
| Verifier 判为 PRE 违规 | 0/5 |
| POST 仍违规 | 0/5 |
