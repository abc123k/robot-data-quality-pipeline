
from pathlib import Path
import sys

import pytest
from mcap.writer import Writer
from rclpy.serialization import serialize_message
from sensor_msgs.msg import JointState

# 将项目根目录加入模块搜索路径
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.detect_anomalies import detect_mcap
from src.detect_anomalies import add_anomaly, write_report, analyze_records

@pytest.fixture
def write_joint_mcap(tmp_path):
    def write(offsets_ms, configure=None):
        path = tmp_path / "joint_states.mcap"
        with path.open("wb") as stream:
            writer = Writer(stream)
            writer.start(profile="ros2")
            schema = writer.register_schema("sensor_msgs/msg/JointState", "ros2msg", b"")
            channel = writer.register_channel("/joint_states", "cdr", schema)
            for index, offset in enumerate(offsets_ms):
                stamp = 1_000_000_000 + offset * 1_000_000
                msg = JointState()
                msg.header.stamp.sec, msg.header.stamp.nanosec = divmod(stamp, 1_000_000_000)
                msg.name = [f"joint_{joint}" for joint in range(1, 7)]
                msg.position = [0.0] * 6
                msg.velocity = [0.0] * 6
                msg.effort = [0.0] * 6
                if configure is not None:
                    configure(msg, index)
                writer.add_message(channel, stamp, serialize_message(msg), stamp, sequence=index)
            writer.finish()
        return path
    return write


def test_detect_normal_mcap(write_joint_mcap):
    """正常数据应当没有异常。"""
    result = detect_mcap(write_joint_mcap([0, 100, 200]))

    assert len(result["records"]) == 3
    assert result["anomalies"] == []


def test_detect_position_and_timing_anomalies(write_joint_mcap):
    """检测位置超限和消息间隔异常。"""
    def inject_position_fault(msg, index):
        if index == 1:
            msg.position[2] = 0.8

    input_file = write_joint_mcap([0, 100, 300], inject_position_fault)
    result = detect_mcap(input_file)
    anomalies = result["anomalies"]

    assert len(result["records"]) == 3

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


def test_detect_integrity_and_nan_anomalies(write_joint_mcap):
    """检测关节名称不匹配和 NaN。"""
    def inject_integrity_fault(msg, index):
        if index == 1:
            msg.name[-1] = "joint_extra"
            msg.position[0] = float("nan")

    input_file = write_joint_mcap([0, 100, 200], inject_integrity_fault)
    result = detect_mcap(input_file)
    anomalies = result["anomalies"]

    assert len(result["records"]) == 3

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


def test_missing_input_file(tmp_path):
    """不存在的文件应当抛出 FileNotFoundError。"""
    missing_file = tmp_path / "not_exist.mcap"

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
