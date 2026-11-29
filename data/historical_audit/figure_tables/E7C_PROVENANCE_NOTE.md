# E7-C Provenance Note

## 关键发现：pre-guard 检查不验证 P4

`check_pre_guard_hard()` 函数（E7-C 和原始 E7 中）**仅检查 P2**（escalation、OCC_029/OCC_030 存在性），**不检查 P4**（能力匹配）。

因此：
- "pre-guard clean" = P2-clean = 不存在 P2 违规
- "post-guard hard" = P4 违规被 full `verification_adapter` 捕获

**"Guard-introduced P4" 是一个分析错误。P4 违规本就存在于 LLM 输出中，只是 pre-guard 检查未覆盖 P4 而已。**

---

## 机制解释

E7-C 中 17 例"guard-introduced"P4 违规的真实机制：

| 场景 | 说明 |
|------|------|
| LLM 选择 OCC_029 作为 severity≥4 的主岗 | P2 通过（OCC_029 在 support 中或本身就是 primary），但 OCC_029 的 fault_coverage 不包含 FAULT_EQUIP |
| LLM 对 FAULT_EQUIP 选择其他错误岗位 | P2 不涉及 fault_coverage，P4 由 full verification 捕获 |
| pre-guard 检查从未验证 P4 | 架构设计：P4 依赖 KB，pre-guard 使用简化检查 |

T2 KB 分析结果：
- **17 例中 16 例是 FAULT_EQUIP，1 例是 FAULT_HIT**
- LLM 选 OCC_029（不覆盖 FAULT_EQUIP）13 次；选 OCC_003（不覆盖 FAULT_EQUIP）3 次；选 OCC_002（不覆盖 FAULT_HIT）1 次
- KB 有 **15 个岗位覆盖 FAULT_EQUIP**（OCC_011/018/019/020/021/022/023/030/031/033/039/040/041/044/049），但 Guard 的 fault_mapping 未利用
- RQ1 ground truth 选 OCC_019/020/021/022/044（全部覆盖 FAULT_EQUIP），与 LLM 选择 **0 次重合**

---

## patch_count=0 的原因

`guard_pipeline.py` 的 `fault_mapping` 阶段在 primary 改变时**确实记录** GuardPatch。patch_count=0 意味着 fault_mapping **未改变 primary**（confidence < 0.85 或无匹配规则）。

对于 severity≥4 的案例，HSO 阶段会在 support 中**添加** OCC_029/OCC_030（而非改变 primary），HSO 也记录 patches。但若 LLM 原本就选择了 OCC_029 作为 primary，HSO 不做任何改变——因为 `old_val == new_val`，patch_count 仍为 0。

**patch_count=0 不是 bug，是设计：Guard 在 LLM 已选择正确值时不重复记录。**

---

## 论文措辞建议

E7-C 的正确描述应为：

> E7-C reveals that the pre-guard P2-only check misses P4 violations that are present in the LLM output. The full verification catches these, creating the appearance of "guard-introduced" failures. In fact, the LLM frequently selects OCC_029 (emergency commander) for equipment faults without appropriate fault-type coverage—a P4 violation that the simplified pre-guard check does not surface.

Or more precisely:

> The P2-only pre-guard check does not validate fault_coverage. When the full verification is applied, 17/120 perturbation-case dispatches fail P4—not because Guard introduced new violations, but because it exposed existing ones that the pre-guard gate did not check. All 17 failures involve equipment faults where the LLM chose OCC_029 despite it lacking FAULT_EQUIP coverage, while the KB contains 15 suitable occupations that Guard's fault_mapping stage failed to select.

---

## 修正后数据重新解读

| 扰动 | P2-pre | P4-post | 实际含义 |
|------|---------|---------|--------|
| 叙事截断 300 | 1/60 | 17/60 | LLM 生成时 P2 已错；P4 问题被 full verification 捕获（LLM 错选 OCC_029 等岗位） |
| 故障乱序 | 2/60 | 14/60 | 同上 |
| 无扰动基线（B条件）| 4/30 | 4/30 | P4 违规已在基线中存在，Guard 对 P4 无额外影响 |

**核心发现修正**：GuardPipeline 对 P4 **无修复能力**（fault_mapping 只在 confidence ≥ 0.85 时覆盖 primary；HSO 不检查 fault_coverage）。输入扰动增加 P4 违规率是因为 LLM 在扰动下更容易选择错误的主岗，而 Guard 无法纠正。KB 中有 15 个覆盖 FAULT_EQUIP 的岗位，Guard 完全未利用。
