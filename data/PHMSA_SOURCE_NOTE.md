# PHMSA 管道事故数据集说明

> 生成时间：2026-08-30
> 来源：PHMSA（Pipeline and Hazardous Materials Safety Administration）官网

## 一、数据来源

美国 PHMSA 官网公开数据：
- 网址：https://www.phmsa.dot.gov/data-and-statistics/pipeline
- 性质：政府公开数据（Public Domain），无需授权即可使用

## 二、三个子数据集

| 数据集 | 文件名 | 记录数 | 说明 |
|--------|--------|--------|------|
| Gas Distribution | incident_gas_distribution_jan2010_present.txt | 1589 | 燃气配送事故 |
| Gas Transmission & Gathering | incident_gas_transmission_gathering_jan2010_present.txt | 2039 | 燃气输气/集输事故 |
| Hazardous Liquid | accident_hazardous_liquid_jan2010_present.txt | 5988 | 危险液体管道事故 |

**总计：9616 条事故记录**

## 三、字段映射说明

### PHMSA → 派工工单 的映射逻辑

| 派工工单字段 | 来源说明 |
|-------------|----------|
| `order_id` | 由 PHMSA_DIST/PHMSA_TRANS/PHMSA_LIQ_报告编号 生成 |
| `type` | 根据 ACCIDENT_CAUSE 字段映射到 FAULT_LEAK/RUPTURE/HIT/EQUIP/GSPT |
| `severity` | 根据伤亡人数 + 泄漏量综合计算（1-5级） |
| `mechanism` | 从 ACCIDENT_CAUSE 文本提取：腐蚀穿孔/第三方破坏/地质灾害/设备故障/误操作 |
| `description` | 取事故叙述（NARRATIVE字段）前512字符 |
| `phmsa_original` | 保留原始 PHMSA 字段，供溯源和 ground truth 标注参考 |

### 严重度计算规则

| 严重度 | 条件 |
|--------|------|
| 5（重大） | 死亡 ≥1人 或 大量泄漏（燃气>100万立方英尺 / 液体>1000桶） |
| 4（严重） | 住院伤害 ≥1人 或 中等泄漏（燃气>5万立方英尺 / 液体>100桶） |
| 3（一般） | 现场处理伤害 或 少量泄漏（>0） |
| 1（隐患） | 无泄漏但有异常记录 |

### 故障类型映射

| PHMSA原因分类 | 派工故障类型 |
|--------------|-------------|
| CORROSION / 内腐蚀 / 外腐蚀 | FAULT_LEAK |
| EXCAVATION / THIRD PARTY DAMAGE | FAULT_HIT |
| NATURAL FORCE / EARTH MOVEMENT / FLOOD | FAULT_RUPTURE |
| MATERIAL/WELD/EQUIPMENT FAILURE | FAULT_EQUIP |
| INCORRECT OPERATION | FAULT_GSPT |

## 四、数据分布统计

### 按故障类型
| 值 | 数量 |
|------|------|
| FAULT_LEAK | 3554 |
| FAULT_EQUIP | 3490 |
| FAULT_GSPT | 1080 |
| FAULT_HIT | 965 |
| FAULT_RUPTURE | 527 |

### 按严重度
| 值 | 数量 |
|------|------|
| 3 | 8412 |
| 4 | 687 |
| 1 | 271 |
| 5 | 246 |

### 按机制
| 值 | 数量 |
|------|------|
| 设备故障 | 3490 |
| 腐蚀穿孔 | 1755 |
| 误操作 | 1080 |
| 其他 | 1073 |
| 第三方破坏 | 965 |
| 材料/焊接缺陷 | 726 |
| 地质灾害 | 527 |

## 五、使用说明

### 作为测试集
1. 从 `phmsa_test_set.jsonl` 读取测试用例
2. 每条用例的 `expected` 字段为 null，需专家根据 fault_mapping.json 规则标注
3. 标注后运行派工Agent，对比输出与标注答案

### 补充说明
- 这些是**真实事故记录**，但不是派工记录（没有"谁去处理的"字段）
- 需要领域专家根据事故描述和 fault_mapping 规则人工标注 expected_primary
- 原始 PHMSA 字段保存在 `phmsa_original` 下，可用于查阅事故详情
- 泄漏量单位：燃气为立方英尺，液体为桶（BBLS）

## 六、引用方式

如果使用此数据集，请引用：
```
U.S. Pipeline and Hazardous Materials Safety Administration (PHMSA).
Pipeline Safety Data. https://www.phmsa.dot.gov/data-and-statistics/pipeline
```

## 七、原始文件

原始 TXT 文件位于 `txt/` 子目录，解压自 PHMSA 官方 ZIP 包：
- gas_distribution.zip
- gas_transmission.zip
- hazardous_liquid.zip
