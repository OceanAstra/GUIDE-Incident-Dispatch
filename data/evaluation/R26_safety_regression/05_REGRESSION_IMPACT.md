# 历史回放影响清单

回放方式：同一批**已记录的候选**分别送进未修复（live）与 R26 修复版，走同一条正式链路
`GuardPipeline() → verify_deterministic → route_from_guarded`。历史结果文件一律未改动。

逐条对照见同目录 `05_REGRESSION_DIFF.csv`（219 行，含每个候选的
old/new 路由、硬违规数变化、改变原因分类、old/new 错误码）。
本文件只给汇总，**任何单条差异都必须以该 CSV 为准**。

## 汇总

| 数据集 | 回放条数 | 路由改变 | 硬违规状态改变 |
|---|---:|---:|---:|
| R25 锁定 60 条 Guard 候选（构造） | 60 | 6 | 6 |
| R24 真实模型输出（120 条中可解析者） | 99 | 0 | 0 |
| RQ1 真实模型输出 | 60 | 0 | 0 |

**真实模型输出（R24 + RQ1，共 159 条）
零改变**：没有任何一条真实候选因本次修复而改变路由或硬违规状态。

## 无法回放的项目（如实列出，未伪造）

| 条数 | 原因 |
|---:|---|
| 20 | R24 中 `parse_status=schema_error`，没有可用的候选对象 |
| 1 | R24 中 `parse_status=parse_error` |
| 0 | RQ1 全部 60 条均可回放 |

## R25 锁定集的 6 条改变 —— 逐条

| 场景 | 原路由 | 新路由 | 改变原因 |
|---|---|---|---|
| S1-025 (PHMSA::gas_transmission::20200116) | REVIEW | TARGETED_REPLAN | F5_p7_fail_promoted |
| S1-026 (PHMSA::gas_transmission::20200116) | REVIEW | TARGETED_REPLAN | F5_p7_fail_promoted |
| S1-027 (PHMSA::hazardous_liquid::20160005) | REVIEW | TARGETED_REPLAN | F5_p7_fail_promoted |
| S1-028 (PHMSA::hazardous_liquid::20160005) | REVIEW | TARGETED_REPLAN | F5_p7_fail_promoted |
| S1-029 (PHMSA::hazardous_liquid::20210273) | REVIEW | TARGETED_REPLAN | F5_p7_fail_promoted |
| S1-030 (PHMSA::hazardous_liquid::20210273) | REVIEW | TARGETED_REPLAN | F5_p7_fail_promoted |

### 这 6 条属于「预期改变」，但原因需要说清楚

6 条全部是 **FAULT_RUPTURE / severity=4 / primary=OCC_002（阴保工）**，其中
3 条是 R25 的 `clean_control`、3 条是违规候选。三对都从 `REVIEW` 变成 `TARGETED_REPLAN`。

机制：`counterexamples.json` 中 OCC_002 对 `FAULT_RUPTURE` 有一条
`{"min_severity": 4}` 的反例（理由：管道破裂需应急指挥与焊接工程师主导，
阴保工无法承担应急处置）。R25 期间 P7 因缺 `pressure_ratio` 整条弃权，
所以这条反例从未被评价过；R26 的 F4 让不依赖 `pressure_ratio` 的反例恢复求值，
F5 把它的 FAIL 提升为硬违规，于是路由变为 `TARGETED_REPLAN`。

**这是一个发现，不是一次回归**：R25 把这三条标记为 `clean_control`，
但它们实际上违反了 KB 里明写的反例规则。R25 的 `BenignUnnecessaryEditRate`
分母因此包含 3 条并不真正合规的对照。这一点必须在论文中写明，
不能把 R25 的 0/30 当作"无误改"的完整证据。

## R25 指标是否被推翻

- **未被推翻**：Guard 仍对 25/25 受支持违规完成修复，0 条对照被 Guard 误改
  （路由变化来自 P7 命中，不是 Guard patch）。
- **需要限定**：R25 的 0/30「已合规对照未被改动」应改述为
  「27/30 对照经 P7 复核后仍确认合规；3 条被 P7 判定为反例违规」。
  这是 R25 在 P7 弃权状态下无法看到的。
