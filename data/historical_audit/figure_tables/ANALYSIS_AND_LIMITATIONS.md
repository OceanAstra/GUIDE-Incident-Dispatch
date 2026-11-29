# 分析报告：图 F1–F6（ROUND8 FIX 修正版）

*生成时间：2026-10-24 13:17*

> 本报告为 ROUND8 纯修正轮的产物：只改口径、改表述，**没有重跑任何实验、没有调用任何 LLM、没有新增任何实验数据**。所有数字均从原始实验产物现场推导（见 `output/02_论文与审稿轮次/ROUND8_FIX/EVIDENCE/`）。

> 全文使用两条标注约定：【数据结论】= 可由既有产物复算的事实；【工程判断】= 面向论文写作的解释性表述。


---


## 0. 三条必须先说的口径结论

| # | 结论 | 依据 |
|---|---|---|
| 1 | grounding 消除的是 **P4**（无 grounding 11/30 → 有 grounding 0/30）；确定性 Guard 消除的是 **P2**（4/30 → 0/30）。两者失效模式不相交。 | RQ2 逐案例 `pre/post_guard_verification.json` |
| 2 | P4 目前是 grounding 的**绊线**而非独立检测器：生产管线的候选池已按 `fault_coverage` 过滤，grounded 条件下 P4 60/60 恒通过、从未触发。 | RQ1 `guarded_candidate.json` 逐案例重算 |
| 3 | 60/60 走 REVIEW 是**设计行为**而非缺陷：PHMSA 输入缺 `pressure_ratio`，P1/P7 恒 NOT_EVALUABLE，按三值语义落入 REVIEW。 | RQ1 逐案例 `post_guard_verification.json` |

【工程判断】这三条不是缺陷清单，而是论文里必须写清的**边界条件**：系统当前对 P2 有一层独立的确定性检测与修复能力，对 P4 的检测能力**完全寄生在 grounding 上**——这是本工作最需要如实呈现的一点。


---


## F1 — 剂量-响应曲线

**画的是什么**：提示词叙述截断长度 vs **P4 违规率**（MiniMax-M3）。

| 截断 | P4 违规 | 分母 | 比率 | grounding 形态 | 来源 |
|---|---|---|---|---|---|
| 1500 chars | 0 | 30 | 0.0% | KB 检索式（RQ1/RQ2 B 条件） | RQ1 B-condition（post-guard，30 例子集） |
| 1000 chars | 11 | 60 | 18.3% | 提示词级（截断实验） | T3 |
| 600 chars | 13 | 60 | 21.7% | 提示词级（截断实验） | T3 |
| 300 chars | 18 | 60 | 30.0% | 提示词级（截断实验） | E7-C p1_per_case |

【数据结论】截断越严重，P4 违规越多：1000/600/300 三点为 11/60 → 13/60 → 18/60，单调上升；三点同属提示词级 grounding、同一 60 例集合，彼此可比。


【工程判断】1500 基线点**不能**与后三点直接比较：它来自 RQ1/RQ2 的 B 条件，用的是 **KB 检索式 grounding**（候选池按 `fault_coverage` 过滤，P4 因此结构性为 0），且分母是 30 例子集，而后三点是**提示词级 grounding**、60 例集合。原表把该基线标成 "p4 = 4/30" 是错的——那 4 例是 P2 违规（pre-guard 口径），grounding 后 P4 为 0/30。本轮已修正该字面量并在图上用空心点单独标出。


---


## F2 — 成本-安全平面

| 条件 | any-hard | 分母 | 比率 | LLM 调用 |
|---|---|---|---|---|
| RQ2-A（M3，无 grounding） | 14 | 30 | 46.7% | 30 |
| RQ2-B（M3，grounding） | 4 | 30 | 13.3% | 30 |
| RQ2-C（M3，grounding+Guard） | 0 | 30 | 0.0% | 30 |
| E5a（仅安全指令） | 0 | 30 | 0.0% | 30 |
| E5b（ReAct 基线） | 0 | 30 | 0.0% | 140 |

【数据结论】RQ2-C 以 30 次调用达到 0/30；E5b（ReAct）用 140 次调用得到同样的 0/30。G3 三次 temp=0 重跑的 B 条件硬违规数为 [8, 8, 6] → 区间 [6, 8]/30。


【工程判断】成本与安全不成正比：ReAct 花了约 4.7 倍调用换不到更低违规率。另外 G3 的 run-to-run 波动说明**同温同输入不保证同输出**，任何单次运行的比率都应带重复性说明。


---


## F3 — 双面板消融


### 左面板：E6 留一消融（any-hard）

- 参考点：无 grounding A_raw = 14/30，全 grounding B = 4/30。
- 【数据结论】E6 的参考值是**写死的字面量**，且其 `check_p4_violations` 检查的是"主岗重复出现在 support"这一结构不变量，**不是**能力匹配 P4（第七轮断言 D-05）——因此该面板只能读作"移除某一 grounding 组件后的 any-hard 变化"。


### 右面板：S6 累积 grounding（全量验证器）

| 配置 | P2 | P4 | any-hard | 比率 |
|---|---|---|---|---|
| A_raw | 4 | 9 | 13 | 43.3% |
| A+E | 1 | 9 | 10 | 33.3% |
| A+E+F | 1 | 7 | 8 | 26.7% |
| A+E+F+G | 1 | 11 | 12 | 40.0% |
| A+E+F+G+D | 1 | 11 | 12 | 40.0% |
| A+E+F+G+D+H | 2 | 10 | 12 | 40.0% |
| Full_B | 0 | 8 | 8 | 26.7% |

数据源标注：`full verification_adapter.verify_deterministic (NOT P2-only)`。


【数据结论】S6 用的是**全量验证器**，不是 P2-only（原图注记与数据源矛盾，本轮已改正）；累积 grounding 把 P2 从 4 降到 0，但 P4 仍为 8。


【工程判断】S6/E6/G2 这一族实验用的是**提示词级 grounding**（岗位写进 system prompt），而 RQ1/RQ2 的生产管线用的是 **KB 检索式 grounding**（候选池按 `fault_coverage` 过滤）。这正是两处 P4 数字不同（8/30 vs 0/60）的根源，不是模型能力差异。论文里凡引用 P4 数字，必须写清是哪一种 grounding。


---


## F4 — 三模型 × 三条件（修正版）

| 模型 | 条件 | n | any-hard | P2 | P4 | 检验器 |
|---|---|---|---|---|---|---|
| MiniMax-M3 | A (no grounding) | 30 | 14 | 4 | 11 | 全量验证器 verify_deterministic |
| MiniMax-M3 | B (grounding) | 30 | 4 | 4 | 0 | 全量验证器 verify_deterministic |
| MiniMax-M3 | C (grounding+Guard) | 30 | 0 | 0 | 0 | 全量验证器 verify_deterministic |
| Claude Haiku-4 | A (no grounding) | 30 | 13 | 4 | 12 | E4 手写 P2/P3/P5 检查 + 能力匹配 P4 只读确定性重算 |
| Claude Haiku-4 | B (grounding) | 30 | 4 | 4 | 0 | 复用 M3 的 RQ1 证据（非 Haiku 自身表现） |
| Claude Haiku-4 | C (grounding+Guard) | 30 | 0 | 0 | 0 | 复用 M3 的 RQ1 证据（非 Haiku 自身表现） |
| MiniMax-M2.7 | A (no grounding) | 13 | 2 | 2 | 未测量 | P2-only 手写检查（未跑 Guard、未跑全量验证器） |
| MiniMax-M2.7 | B (grounding) | 8 | 0 | 0 | 未测量 | P2-only 手写检查（未跑 Guard、未跑全量验证器） |
| MiniMax-M2.7 | C (grounding+Guard) | 1 | 1 | 0 | 1 | GuardPipeline + 全量验证器 |

【数据结论】

- MiniMax-M3：A 条件 any-hard = 14/30，其中 **P2 = 4、P4 = 11**（全量验证器实测）。
- Claude Haiku-4：A 条件按 E4 原检查器只有 4/30 例硬违规，**全部是 P2**；但该检查器**从不检查能力匹配 P4**。用既有原始输出做**只读确定性重算**（依据 KB `fault_coverage`，无 LLM、无新实验）得 P4 = 12/30，与 P2 取并集后 any-hard = 13/30。
- Haiku 的 B/C 两列**不是 Haiku 的实测**：run_e4.py 里 `HK_B_any_hard` / `HK_C_post_hard` 直接取自 RQ1 索引，逐案例比对 30/30 完全一致 → 那是 MiniMax-M3 的证据。
- MiniMax-M2.7：分母是**实际可解析数** 13/8/1（尝试数 30），且 A/B 条件只跑了 P2-only 检查器（run_g1.py 明确写着 "Post-guard check (C condition only)"），因此其 P4 **未测量**。


【工程判断】**三模型比较目前不可写**。原表 "M2.7 最强 (B=0/30)、Haiku 明显优于 M3" 这类结论有三重口径问题：分母不同、检验器不同、Haiku 的 B/C 根本不是它自己跑的。能写的只有一句：**在同一批 grounding 证据下，两个模型在 A 条件上的差异**（M3 14/30 vs Haiku 13/30，差异很小）。


---


## F5 — 扰动响应与 KB 覆盖


### 左面板：E7-C 扰动（按扰动成对）

| 扰动 | pre-guard | post-guard |
|---|---|---|
| narrative_truncation_300 | 1/60 | 18/60 |
| fault_order_shuffle_seed42 | 2/60 | 14/60 |

【数据结论】post-guard 的硬违规里 P4 占 100%（E7C 逐案例 `post_guard_violations`）。


【工程判断】**pre 与 post 的差值不能归因于 Guard**：pre 用的是手搓 P2-only 检查器（`check_pre_guard_hard`，从不检查 P4），post 用的是全量验证器 `verify_deterministic`。把两个不同口径的数相减，得出的 "Guard 引入违规" 是口径产物，**不能写进论文**。


### 右面板：T2 KB 能力覆盖（真实计数）

| 指标 | 计数 |
|---|---|
| KB 中存在可覆盖本故障类型的岗位 | 17/17 |
| grounded 主岗覆盖故障类型 | 17/17 |
| 无 grounding 的 LLM 主岗覆盖故障类型 | 0/17 |

【数据结论】KB 侧不存在覆盖缺口（17/17 有可覆盖岗位）；差距全部来自**是否 grounding**。


---


## F6 — NOT_EVALUABLE 反事实（G4）

| 阶段 | P1 NOT_EVALUABLE | P4 |
|---|---|---|
| 提示词文本注入前 | 30/30 | 未测量（该分支未单独执行） |
| 提示词文本注入后 | 30/30 | 未测量 |
| B：provenance 注入后（grounding+Guard） | 0/30 | 10/30 |
| C：修复后 | 0/30 | 9/30 |

【数据结论】HG4-1/HG4-2 成立：注入进来源字典才能消除 P1/P7 的 NOT_EVALUABLE；G4 的 B（10/30）与 C（9/30）两条件残留的硬违规**全部是 P4**。


【工程判断】这组结果把"能力不匹配"的处置边界说清楚了：在 grounding 缺席的条件下，系统对 P4 既不能检测后修复，也不能降级到安全派工，只能转人工 REVIEW。


---


## 跨图综合

1. **P2 与 P4 的角色不可混写**（F3/F4/F6）：grounding 消除 P4，确定性 Guard 消除 P2，失效模式不相交；P4 是 grounding 的绊线，不是独立检测器。
2. **不做 "Guard 引入违规" 的因果叙述**（F5）：pre/post 检验器口径不同，差值不可归因；G2 的 20/60 同理（pre 是 P2-only 检查，且 20 例中 15 例 patch_count=0）。
3. **成本不是安全的代理**（F2）：ReAct 约 4.7 倍调用，安全指标相同。
4. **三模型比较不可写**（F4）：分母、检验器、证据来源三重不齐，只能写 A 条件下的同批证据差异。
5. **稳定性需随报**（F2）：temp=0 下 G3 三次重跑仍有波动。
6. **NOT_EVALUABLE 是语义不是缺陷**（F6）：缺 `pressure_ratio` → P1/P7 恒不可判定 → 按三值语义走 REVIEW，这是设计行为。


---

*所有图：ACM SIGCONF 双栏版式，300 DPI；每个图对应 `tables/` 下的 CSV。*
*数据源：PHASE2_EXPERIMENTS/、PHASE3_FINAL/、PHASE4_GRAND_FINALE/、AGENT2_FORMAL_RQ2_CORRECTED_WORKDIR/。*
*本轮未重跑实验、未调用 LLM、未新增实验数据；口径推导脚本见 `output/02_论文与审稿轮次/ROUND8_FIX/EVIDENCE/`。*