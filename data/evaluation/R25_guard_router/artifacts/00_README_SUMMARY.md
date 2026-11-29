# Agent2 · Guard 安全纠正与 Router 分流可靠性补强 — 结果包

执行日期 **2026-11-16** · 交付版本 1 · 无真实模型调用（全部为冻结确定性代码）

## 一句话结论

在**预先锁定**的合约测试集合上，冻结 Guard 对定义内违规 **25/25** 修复成功
（100.0%，Wilson95 86.68–100.0%），对已合规候选
**0/30** 发生不必要改动（0.0%），
GuardPatch 审计完整率 **39/39**；
Router 五分支合同准确率 **25/27**（92.59%），不安全放行 **0** 次。
这些都是**合约/回归**层面的结论，**不是**真实工业派工正确率。

## 三个必须与数字一起读的限定

1. **oracle 是系统自身的规则文本**（`guard_pipeline.py` / `verification_adapter.py`），
   不是独立行业真值。所有 `source_tier` 均为 `A2_CONTRACT`；本包没有 `EXTERNAL_REFERENCE` 层。
2. **"违规候选"由规则构造，不是模型输出**。30 个事故提供真实的故障上下文与 UID，
   派工字段由规则派生构造器生成。因此这测的是**机制是否按规范工作**，不是模型是否会犯错。
3. **Guard 比 Verifier 更严格**（severity≥5 强制 CRITICAL，而 Verifier 接受 REQUIRED），
   这类修补在 Verifier 视角下不可见。主分母已按锁定措辞取 `25/25`，
   宽松分母 30/30 单独列出。

## 已知缺陷（记录，未修复）

P7 returns NOT_EVALUABLE whenever pressure_ratio is MISSING_UNKNOWN, even for counterexample rules that do not reference pressure_ratio (75 of 76 counterexamples do not; only 1 is pressure-gated)

正式 runner 不接完整性校验器，`EXECUTION_RECOVERY` 的完整性通道不可达：
接线后 4/4 可达，
不接线 0/4 可达。

**锁定后新发现（POST-HOC，未计入任何锁定指标）**：空主岗不被判违规。
`primary=""` 且 `support` 非空的派工方案，P3 判 PASS、P4 因主岗为空短路判 PASS，
最终路由 **ACCEPT**。此外 HSO 用 `startswith("CREW_EMERGENCY")` 判班组，
而 `ontology_integrity` 用精确匹配，`CREW_EMERGENCY_01` 在正式路径下无任何阶段纠正
（路由 REVIEW）。详见 `02_GUARD/postlock_observations.json`。

## 目录

```
00_README_SUMMARY.md
01_PROTOCOL_LOCKED/     锁定协议、场景清单与哈希（测量前封存）
02_GUARD/               逐条 Guard 结果、patch 审计、诊断边界、失败样例
03_ROUTER/              逐条 Router 结果、接线对照
04_STATISTICS/          stats.py、论文表格、作图数据
05_REPRODUCE/           测试脚本、环境说明、来源清单
06_PAPER/               证据-主张矩阵、Methods/Experiments 草稿、Limitations
07_ACCEPTANCE.md        验收清单
```

## 与既有结果的关系

RQ1（7→0 / 25→0）、RQ2（R24 四组 POST ITT 5/4/8/5，Holm p=1.0）、RQ3（后处理 p50≈944.66µs）
**全部原样保留**，本包不重跑、不覆盖、不改写。本包回答的是不同的问题：
机制在合约层面是否按规范工作。

## 必须披露：主分母曾修订过一次

首次实现把"目标规则触发"当作修复率分母（eligible = violation candidate whose named rule fired  -> 30/30）。
在看到 F4 族在 Verifier 视角下 PRE 并无违规之后，主分母改为
"规则触发**且** PRE 存在硬违规"（eligible = rule fired AND a PRE hard violation existed  -> 25/25）。
这是**在已观察到结果之后**对预先注册指标的修改，方向是收紧而非放松，
但仍属事后修改，故在此明示：

- 两个数字在 `04_STATISTICS/tables_for_paper.md` 中**同时列出**，不单选有利者；
- 修订**不改变成功率**（两种分母下修复率都是 100%），只改变哪些行计入分母；
- 该修订的全部记录见 `01_PROTOCOL_LOCKED/freeze_record.json`
  → `phase3.DENOMINATOR_REVISION_DISCLOSURE`。
