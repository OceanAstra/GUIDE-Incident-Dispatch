# 论文措辞边界（R26 之后）

## 可以写

- 「R26 修复后的实现中，空主岗、非法 ID、非法班组 ID 分别产生
  `P3:PRIMARY_REQUIRED`、`INVALID_OCCUPATION_ID`、`INVALID_CREW_ID`，
  并进入 `TARGETED_REPLAN` / `EXECUTION_RECOVERY`；22 条定点回归全部符合预期。」
- 「P7 的反例评价改为规则级三态：不依赖 `pressure_ratio` 的反例恢复求值，
  依赖它的反例返回 `NOT_EVALUABLE` 而非 PASS。」
- 「P7 主岗反例命中现已成为硬违规并阻止 ACCEPT。」
- 「修复只改动 5 个文件；另 2 个文件（contracts.py、ontology_integrity.py）字节未变；
  活体原始树在修复前后哈希一致。」

## 必须限缩

- 「不安全 ACCEPT = 0」必须限定为：**在本次回放的 241 条候选上**
  （22 定点 + 60 R25 + 99 R24 + 60 RQ1），且使用本包明确定义的判据
  （空主岗 / 硬违规 / 校验错误 / NOT_EVALUABLE / 独立 ID 复核）。
  不能写成「路由器不可能不安全放行」——反例域远大于本测试集。
- 「R25 的 0/30 误改率」需要改述：其中 3 条对照实为 P7 反例违规（见 05）。
- `EXECUTION_RECOVERY` 的完整性通道现在默认开启，但这属于实现变更，
  不能倒推说「历史 RQ 里该通道一直可达」。

## 不能写

- 不能写「修复提升了真实工业派工准确率」——本轮零模型调用、零新工业标签。
- 不能把 R26 的修复回填成 RQ1/RQ2/RQ3/R25 的结果；那些数字属于旧冻结版。
- 不能写「P7 缺陷已完全解决」：本轮只解决了弃权粒度和 FAIL 聚合；
  反例库本身的覆盖与正确性未评估。
- 不能写「`fault_mapping` 阶段已启用」：它仍因 `fault_mapping_result=None` 而不生效，
  本轮按要求只登记不扩展。
