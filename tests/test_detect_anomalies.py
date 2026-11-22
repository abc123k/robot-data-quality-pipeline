
from pathlib import Path
import sys

import pytest

# 将项目根目录加入模块搜索路径
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.detect_anomalies import detect_mcap
from src.detect_anomalies import add_anomaly, write_report, analyze_records

DATA_DIR = PROJECT_ROOT / "data"


def test_detect_normal_mcap():
    """正常数据应当没有异常。"""
    input_file = (
        DATA_DIR
        / "normal"
        / "rosbag2_2026_11_17-13_00_50_0.mcap"
    )

    result = detect_mcap(input_file)

    assert len(result["records"]) == 1367
    assert result["anomalies"] == []


def test_detect_position_and_timing_anomalies():
    """检测位置超限和消息间隔异常。"""
    input_file = (
        DATA_DIR
        / "fault_injection"
        / "rosbag2_2026_11_17-16_29_55_0.mcap"
    )

    result = detect_mcap(input_file)
    anomalies = result["anomalies"]

    assert len(result["records"]) == 319

    assert any(
        item["reason"] == "超过实验阈值"
        and item["joint"] == "joint_3"
        and item["field"] == "position"
        for item in anomalies
    )

    assert any(
        item["reason"] == "消息间隔过长"
        for item in anomalies
    )


def test_detect_integrity_and_nan_anomalies():
    """检测关节名称不匹配和 NaN。"""
    input_file = (
        DATA_DIR
        / "fault_injection"
        / "rosbag2_2026_11_17-16_43_38_0.mcap"
    )

    result = detect_mcap(input_file)
    anomalies = result["anomalies"]

    assert len(result["records"]) == 338

    assert any(
        item["reason"] == "关节名称集合与预期不一致"
        for item in anomalies
    )

    assert any(
        item["reason"] == "NaN或Inf"
        and item["joint"] == "joint_1"
        and item["field"] == "position"
        for item in anomalies
    )


def test_missing_input_file():
    """不存在的文件应当抛出 FileNotFoundError。"""
    missing_file = DATA_DIR / "not_exist.mcap"

    with pytest.raises(FileNotFoundError):
        detect_mcap(missing_file)

def test_add_anomaly():
    """验证异常记录的数据结构。"""
    anomalies = []

    add_anomaly(
        anomalies,
        123456789,
        "joint_1",
        "position",
        0.8,
        "超过实验阈值",
        "数值范围"
    )

    assert len(anomalies) == 1
    assert anomalies[0]["joint"] == "joint_1"
    assert anomalies[0]["field"] == "position"
    assert anomalies[0]["value"] == 0.8
    assert anomalies[0]["category"] == "数值范围"


def test_write_report(tmp_path):
    """验证 CSV 报告能够正确生成。"""
    anomalies = [
        {
            "timestamp_ns": 123456789,
            "joint": "joint_1",
            "field": "position",
            "value": 0.8,
            "reason": "超过实验阈值",
            "category": "数值范围"
        }
    ]

    output_file = tmp_path / "anomaly_report.csv"

    result = write_report(anomalies, output_file)

    assert result.is_file()

    content = result.read_text(encoding="utf-8-sig")

    assert "joint_1" in content
    assert "position" in content
    assert "超过实验阈值" in content

def make_record(timestamp, velocity=0.0):
    return {
        "timestamp": timestamp,
        "joints": {
            "joint_1": {
                "position": 0.0,
                "velocity": velocity,
                "effort": 0.0
            }
        }
    }


def test_duplicate_timestamps():
    result = analyze_records([
        make_record(1_000_000_000),
        make_record(1_000_000_000),
    ])

    assert any(
        item["reason"] == "重复时间戳"
        for item in result["anomalies"]
    )
    assert result["intervals"] == []


def test_timestamp_goes_backwards():
    result = analyze_records([
        make_record(2_000_000_000),
        make_record(1_000_000_000),
    ])

    assert any(
        item["reason"] == "时间戳倒退"
        for item in result["anomalies"]
    )
    assert result["intervals"] == []


def test_velocity_jump():
    result = analyze_records([
        make_record(1_000_000_000, velocity=0.0),
        make_record(1_100_000_000, velocity=0.5),
    ])

    assert any(
        item["reason"] == "速度突变"
        and item["joint"] == "joint_1"
        for item in result["anomalies"]
    )


def test_message_interval_too_long():
    result = analyze_records([
        make_record(1_000_000_000),
        make_record(1_200_000_000),
    ])

    assert any(
        item["reason"] == "消息间隔过长"
        for item in result["anomalies"]
    )
