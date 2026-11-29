#!/usr/bin/env python3
"""
PHMSA 管道事故数据解析脚本
=============================

用途：将 PHMSA（美国管道与危险品安全管理局）公开的管道事故数据，
      转换为派工Agent可用的测试用例格式。

数据来源：
  - PHMSA 官网：https://www.phmsa.dot.gov/data-and-statistics/pipeline
  - 数据为政府公开数据（Public Domain），无需授权即可使用

三个数据集：
  1. Gas Distribution（燃气配送）：incident_gas_distribution_jan2010_present.txt
  2. Gas Transmission & Gathering（燃气输气/集输）：incident_gas_transmission_gathering_jan2010_present.txt
  3. Hazardous Liquid（危险液体）：accident_hazardous_liquid_jan2010_present.txt

字段映射说明：
  PHMSA字段 → 派工工单字段 的映射逻辑详见下文各函数注释。

输出文件：
  - phmsa_test_set.jsonl    : 所有转换后的测试用例
  - phmsa_statistics.json   : 数据统计摘要
  - 数据说明.md             : 本脚本的详细文档

使用方法：
  python3 parse_phmsa.py
"""

import json
import re
from pathlib import Path
from collections import Counter

# ============================================================================
# 配置
# ============================================================================
DATA_DIR = Path(__file__).parent / "txt"
OUTPUT_DIR = Path(__file__).parent
TEST_SET_FILE = OUTPUT_DIR / "phmsa_test_set.jsonl"
STATS_FILE = OUTPUT_DIR / "phmsa_statistics.json"
README_FILE = OUTPUT_DIR / "数据说明.md"

# ============================================================================
# 故障类型映射表（PHMSA → 派工Agent的FAULT_TYPE）
# ============================================================================
# PHMSA 的事故原因分类（ACCIDENT_CAUSE 或类似字段）需要映射到派工场景
# 这里基于 PHMSA 官方原因分类进行映射
#
# PHMSA 官方原因分类（简化版）：
#   - CORROSION failure（包括内腐蚀、外腐蚀、应力腐蚀）
#   - EXCAVATION damage（第三方破坏）
#   - NATURAL FORCE DAMAGE（地质灾害：洪水、滑坡、地震等）
#   - MATERIAL/WELD/EQUIPMENT failure（设备/焊接/材料缺陷）
#   - INCORRECT OPERATION（误操作）
#   - OTHER（其他）
#
# → 映射到派工Agent的 fault_mapping.json 规则

FAULT_TYPE_MAP = {
    # 腐蚀类 → LEAK（腐蚀穿孔导致泄漏）
    "CORROSION": "FAULT_LEAK",
    "INTERNAL CORROSION": "FAULT_LEAK",
    "EXTERNAL CORROSION": "FAULT_LEAK",
    "STRESS CORROSION CRACKING": "FAULT_LEAK",
    # 第三方破坏 → HIT
    "EXCAVATION DAMAGE": "FAULT_HIT",
    "THIRD PARTY DAMAGE": "FAULT_HIT",
    # 地质灾害 → RUPTURE（管道破裂）
    "NATURAL FORCE DAMAGE": "FAULT_RUPTURE",
    "EARTH MOVEMENT": "FAULT_RUPTURE",
    "FLOODING": "FAULT_RUPTURE",
    "LANDSLIDE": "FAULT_RUPTURE",
    "HEAVY RAINS": "FAULT_RUPTURE",
    # 设备/材料缺陷 → EQUIP
    "MATERIAL WELD EQUIPMENT FAILURE": "FAULT_EQUIP",
    "PIPE MATERIAL": "FAULT_EQUIP",
    "WELD FAILURE": "FAULT_EQUIP",
    "EQUIPMENT FAILURE": "FAULT_EQUIP",
    "VALVE FAILURE": "FAULT_EQUIP",
    # 误操作 → GSPT
    "INCORRECT OPERATION": "FAULT_GSPT",
    "OPERATOR ERROR": "FAULT_GSPT",
}

# ============================================================================
# 严重度量表（基于伤亡+泄漏量的综合指标）
# ============================================================================
# severity 1-5 映射规则：
#   5 = 重大事故：死亡 或 大量泄漏（>1000桶 或 >1000万立方英尺）
#   4 = 严重事故：住院伤害 或 中等泄漏（100-1000桶）
#   3 = 一般事故：现场处理伤害 或 少量泄漏（<100桶）
#   2 = 轻微事件：无伤亡但有泄漏
#   1 = 隐患/未遂事件：无泄漏但有异常

def compute_severity(row: dict, dataset_type: str) -> int:
    """
    根据事故的伤亡和泄漏量计算严重度等级。

    参数：
        row: 解析后的事故记录字典
        dataset_type: 'gas_distribution' | 'gas_transmission' | 'hazardous_liquid'

    返回：
        int: 严重度 1-5
    """
    # 检查伤亡
    fatalities = _safe_int(row.get("NUM_EMP_FATALITIES", 0))
    fatalities += _safe_int(row.get("NUM_ER_FATALITIES", 0))
    if fatalities > 0:
        return 5

    # 检查 hospitalizations（住院伤害）
    # 注：部分数据集有 NUM_EMP_HOSPITALIZED 字段
    hospitalized = _safe_int(row.get("NUM_EMP_HOSPITALIZED", 0))
    if hospitalized > 0:
        return 4

    # 检查泄漏量
    if dataset_type == "hazardous_liquid":
        # 危险液体用桶（BBLS）
        release = _safe_float(row.get("UNINTENTIONAL_RELEASE_BBLS", 0))
        if release > 1000:
            return 5
        elif release > 100:
            return 4
        elif release > 0:
            return 3
        else:
            return 1
    else:
        # 气体用立方英尺或立方米
        release_str = row.get("UNINTENTIONAL_RELEASE", "0")
        # 尝试提取数字（可能包含逗号）
        release = _safe_float(release_str.replace(",", ""))
        if release > 1_000_000:  # >100万立方英尺
            return 5
        elif release > 50_000:   # >5万立方英尺
            return 4
        elif release > 0:
            return 3
        else:
            return 1

# ============================================================================
# 机制/原因提取
# ============================================================================

def extract_mechanism(cause_text: str) -> str:
    """
    从事故原因文本中提取派工场景的 mechanism（机制）字段。

    参数：
        cause_text: PHMSA 原始原因描述字符串

    返回：
        str: mechanism 字符串，用于匹配 fault_mapping.json 规则
    """
    if not cause_text:
        return "未知机制"

    cause_upper = cause_text.upper()

    # 腐蚀类
    if "CORROSION" in cause_upper:
        if "INTERNAL" in cause_upper:
            return "内腐蚀"
        elif "EXTERNAL" in cause_upper:
            return "外腐蚀"
        elif "SCC" in cause_upper or "STRESS" in cause_upper:
            return "应力腐蚀开裂"
        else:
            return "腐蚀穿孔"

    # 第三方破坏
    if "EXCAVATION" in cause_upper or "THIRD PARTY" in cause_upper:
        return "第三方破坏"

    # 地质灾害
    if "NATURAL" in cause_upper or "EARTH" in cause_upper or "FLOOD" in cause_upper:
        if "LAND" in cause_upper or "SLIDE" in cause_upper:
            return "滑坡"
        elif "FLOOD" in cause_upper or "HEAVY RAIN" in cause_upper:
            return "洪涝"
        elif "EARTHQUAKE" in cause_upper or "SEISM" in cause_upper:
            return "地震"
        else:
            return "地质灾害"

    # 设备/材料缺陷
    if "MATERIAL" in cause_upper or "WELD" in cause_upper:
        return "材料/焊接缺陷"
    if "EQUIPMENT" in cause_upper or "VALVE" in cause_upper:
        return "设备故障"

    # 误操作
    if "OPERATION" in cause_upper or "OPERATOR" in cause_upper:
        return "误操作"

    return "其他"

# ============================================================================
# 工具函数
# ============================================================================

def _safe_int(val) -> int:
    """安全转换为整数"""
    if val is None:
        return 0
    try:
        return int(str(val).replace(",", "").strip())
    except (ValueError, AttributeError):
        return 0

def _safe_float(val) -> float:
    """安全转换为浮点数"""
    if val is None:
        return 0.0
    try:
        return float(str(val).replace(",", "").strip())
    except (ValueError, AttributeError):
        return 0.0

def _clean_str(val) -> str:
    """清理字符串"""
    if val is None:
        return ""
    return str(val).strip().replace('"', "'")

# ============================================================================
# 主解析函数
# ============================================================================

def parse_txt_file(filepath: Path, dataset_type: str) -> list[dict]:
    """
    解析单个 PHMSA TXT 文件。

    参数：
        filepath: TXT 文件路径
        dataset_type: 'gas_distribution' | 'gas_transmission' | 'hazardous_liquid'

    返回：
        list[dict]: 解析后的字典列表，每条代表一个事故记录
    """
    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    if not lines:
        return []

    # 第一行是表头（字段名）
    headers = [h.strip() for h in lines[0].strip().split("\t")]

    records = []
    for i, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue

        fields = line.strip().split("\t")
        # 补齐字段数量（某些记录可能少一列）
        while len(fields) < len(headers):
            fields.append("")

        record = dict(zip(headers, fields[:len(headers)]))
        records.append(record)

    return records

def convert_to_dispatch_case(record: dict, dataset_type: str, index: int) -> dict:
    """
    将 PHMSA 事故记录转换为派工Agent的测试用例格式。

    字段映射：
        PHMSA record → 派工工单 fault 字典

    转换逻辑：
        - order_id: 由 dataset_type + 行号 生成唯一ID
        - type: 根据事故原因映射到 FAULT_LEAK/RUPTURE/HIT/EQUIP/GSPT
        - severity: 根据伤亡+泄漏量综合计算（1-5级）
        - mechanism: 从原因文本提取
        - description: 取事故叙述的前512字符
        - 原始字段保留在 'phmsa_original' 下供溯源

    参数：
        record: parse_txt_file 返回的单条事故记录
        dataset_type: 数据集类型标识
        index: 记录序号（用于生成唯一ID）

    返回：
        dict: 派工测试用例格式的字典
    """
    # 计算严重度
    severity = compute_severity(record, dataset_type)

    # 提取故障类型
    cause = record.get("ACCIDENT_CAUSE", record.get("CAUSE", ""))
    fault_type = FAULT_TYPE_MAP.get(cause.upper() if cause else "", "FAULT_LEAK")

    # 提取机制
    mechanism = extract_mechanism(cause)

    # 提取泄漏介质
    commodity = _clean_str(record.get("COMMODITY_RELEASED_TYPE", ""))

    # 构造 description（事故叙述摘要）
    narrative = _clean_str(record.get("NARRATIVE", ""))
    if not narrative:
        narrative = _clean_str(record.get("ACCIDENT_DESCRIPTION", ""))
    description = narrative[:512] if narrative else f"{commodity}管道事故"

    # 生成唯一ID
    report_num = _clean_str(record.get("REPORT_NUMBER", str(index)))
    order_id = f"PHMSA_{dataset_type[:3].upper()}_{report_num}"

    # 构造派工工单格式（与派工Agent的输入格式一致）
    dispatch_case = {
        "order_id": order_id,
        "type": fault_type,
        "severity": severity,
        "mechanism": mechanism,
        "commodity": commodity,
        "description": description,
        # 以下字段用于ground truth对比
        "phmsa_original": {
            "dataset": dataset_type,
            "report_number": _clean_str(record.get("REPORT_NUMBER", "")),
            "operator_name": _clean_str(record.get("NAME", "")),
            "location_state": _clean_str(record.get("LOCATION_STATE_ABBREVIATION", "")),
            "local_datetime": _clean_str(record.get("LOCAL_DATETIME", "")),
            "accident_cause": _clean_str(cause),
            "unintentional_release": _clean_str(record.get("UNINTENTIONAL_RELEASE", "")),
            "fatalities": _safe_int(record.get("NUM_EMP_FATALITIES", 0)),
            "hospitalized": _safe_int(record.get("NUM_EMP_HOSPITALIZED", 0)),
        },
        # 以下字段暂时为空，留给专家标注
        # 标注时根据 fault_mapping.json 规则和 GB 32167-2015 确定
        "expected": None,
        "annotation_notes": "",
    }

    return dispatch_case

# ============================================================================
# 主程序
# ============================================================================

def main():
    print("=" * 60)
    print("PHMSA 管道事故数据 → 派工测试用例 转换脚本")
    print("=" * 60)

    datasets = [
        ("gas_distribution", DATA_DIR / "incident_gas_distribution_jan2010_present.txt"),
        ("gas_transmission", DATA_DIR / "incident_gas_transmission_gathering_jan2010_present.txt"),
        ("hazardous_liquid", DATA_DIR / "accident_hazardous_liquid_jan2010_present.txt"),
    ]

    all_cases = []
    stats = {
        "total_cases": 0,
        "by_dataset": {},
        "by_fault_type": Counter(),
        "by_severity": Counter(),
        "by_mechanism": Counter(),
    }

    for dataset_type, filepath in datasets:
        print(f"\n处理数据集: {dataset_type}")
        print(f"  文件: {filepath}")

        # 解析 TXT
        records = parse_txt_file(filepath, dataset_type)
        print(f"  原始记录数: {len(records)}")

        # 转换为派工用例
        cases = []
        for i, record in enumerate(records):
            case = convert_to_dispatch_case(record, dataset_type, i)
            cases.append(case)
            all_cases.append(case)

        print(f"  转换后用例数: {len(cases)}")
        stats["by_dataset"][dataset_type] = len(cases)

        # 统计分布
        for case in cases:
            stats["by_fault_type"][case["type"]] += 1
            stats["by_severity"][case["severity"]] += 1
            stats["by_mechanism"][case["mechanism"]] += 1

    stats["total_cases"] = len(all_cases)

    # 保存测试集 JSONL
    print(f"\n保存测试集到: {TEST_SET_FILE}")
    with open(TEST_SET_FILE, "w", encoding="utf-8") as f:
        for case in all_cases:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")

    # 保存统计
    stats["by_fault_type"] = dict(stats["by_fault_type"])
    stats["by_severity"] = dict(stats["by_severity"])
    stats["by_mechanism"] = dict(stats["by_mechanism"])
    with open(STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    # 生成数据说明
    readme_content = f"""# PHMSA 管道事故数据集说明

> 生成时间：2026-08-30
> 来源：PHMSA（Pipeline and Hazardous Materials Safety Administration）官网

## 一、数据来源

美国 PHMSA 官网公开数据：
- 网址：https://www.phmsa.dot.gov/data-and-statistics/pipeline
- 性质：政府公开数据（Public Domain），无需授权即可使用

## 二、三个子数据集

| 数据集 | 文件名 | 记录数 | 说明 |
|--------|--------|--------|------|
| Gas Distribution | incident_gas_distribution_jan2010_present.txt | {stats['by_dataset'].get('gas_distribution', 0)} | 燃气配送事故 |
| Gas Transmission & Gathering | incident_gas_transmission_gathering_jan2010_present.txt | {stats['by_dataset'].get('gas_transmission', 0)} | 燃气输气/集输事故 |
| Hazardous Liquid | accident_hazardous_liquid_jan2010_present.txt | {stats['by_dataset'].get('hazardous_liquid', 0)} | 危险液体管道事故 |

**总计：{stats['total_cases']} 条事故记录**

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
{_format_counter(stats['by_fault_type'])}

### 按严重度
{_format_counter(stats['by_severity'])}

### 按机制
{_format_counter(stats['by_mechanism'])}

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
"""
    with open(README_FILE, "w", encoding="utf-8") as f:
        f.write(readme_content)

    print("\n" + "=" * 60)
    print("转换完成！")
    print(f"  测试用例: {TEST_SET_FILE}")
    print(f"  统计数据: {STATS_FILE}")
    print(f"  数据说明: {README_FILE}")
    print("=" * 60)
    print(f"\n总计: {stats['total_cases']} 条测试用例")
    print(f"故障类型分布: {dict(stats['by_fault_type'])}")
    print(f"严重度分布: {dict(stats['by_severity'])}")

def _format_counter(counter: dict) -> str:
    """格式化 Counter 统计结果为 Markdown 表格"""
    if not counter:
        return "无数据"
    lines = ["| 值 | 数量 |", "|------|------|"]
    for key, count in sorted(counter.items(), key=lambda x: -x[1]):
        lines.append(f"| {key} | {count} |")
    return "\n".join(lines)

if __name__ == "__main__":
    main()
