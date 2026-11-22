
from pathlib import Path
import argparse
from collections import Counter
from statistics import median
import csv
import math

from mcap.reader import make_reader
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message


# =========================
# 1. 基础配置
# =========================

BASE_DIR = Path(__file__).resolve().parent.parent

msg_cls = get_message("sensor_msgs/msg/JointState")

EXPECTED_JOINTS = {
    "joint_1", "joint_2", "joint_3",
    "joint_4", "joint_5", "joint_6"
}

# 以下均为当前模拟数据的教学实验阈值
POSITION_LIMIT = 0.55
VELOCITY_LIMIT = 0.60
EFFORT_LIMIT = 2.10
VELOCITY_JUMP_LIMIT = 0.25

# 模拟器目标发布频率为 10Hz
EXPECTED_INTERVAL = 0.1
GAP_LIMIT = EXPECTED_INTERVAL * 1.5


# =========================
# 2. 异常记录
# =========================

def add_anomaly(anomalies, timestamp, joint, field, value, reason, category):
    anomalies.append({
        "timestamp_ns": timestamp,
        "joint": joint,
        "field": field,
        "value": value,
        "reason": reason,
        "category": category
    })

def analyze_records(records):
    """
    对已经解码的关节记录进行时间序列分析。
    检查时间戳、消息间隔和速度突变。
    """
    anomalies = []
    intervals = []

    # 时间戳和消息间隔检查
    for i in range(1, len(records)):
        previous = records[i - 1]["timestamp"]
        current = records[i]["timestamp"]

        if current == previous:
            add_anomaly(
                anomalies, current, "ALL", "timestamp",
                current, "重复时间戳", "时间戳"
            )
        elif current < previous:
            add_anomaly(
                anomalies, current, "ALL", "timestamp",
                current, "时间戳倒退", "时间戳"
            )
        else:
            gap = (current - previous) / 1e9
            intervals.append(gap)

            if gap > GAP_LIMIT:
                add_anomaly(
                    anomalies, current, "ALL", "interval",
                    round(gap, 6), "消息间隔过长", "频率"
                )

    # 速度突变检查
    for i in range(1, len(records)):
        previous = records[i - 1]["joints"]
        current = records[i]["joints"]
        timestamp = records[i]["timestamp"]

        for name in current:
            if name not in previous:
                continue

            old_velocity = previous[name]["velocity"]
            new_velocity = current[name]["velocity"]

            if (
                math.isfinite(old_velocity)
                and math.isfinite(new_velocity)
                and abs(new_velocity - old_velocity) > VELOCITY_JUMP_LIMIT
            ):
                add_anomaly(
                    anomalies, timestamp, name, "velocity",
                    new_velocity, "速度突变", "运动连续性"
                )

    return {
        "anomalies": anomalies,
        "intervals": intervals
    }

# =========================
# 3. MCAP 数据检测
# =========================

def detect_mcap(input_path):
    input_path = Path(input_path).resolve()

    if not input_path.is_file():
        raise FileNotFoundError(f"输入文件不存在: {input_path}")

    records = []
    anomalies = []

    with open(input_path, "rb") as f:
        reader = make_reader(f)

        for schema, channel, message in reader.iter_messages():

            if channel.topic != "/joint_states":
                continue

            timestamp = message.log_time

            try:
                msg = deserialize_message(message.data, msg_cls)
            except Exception as exc:
                add_anomaly(
                    anomalies, timestamp, "ALL", "message",
                    str(exc), "消息反序列化失败", "完整性"
                )
                continue

            # 检查字段长度
            lengths = [
                len(msg.name),
                len(msg.position),
                len(msg.velocity),
                len(msg.effort)
            ]

            if len(set(lengths)) != 1:
                add_anomaly(
                    anomalies, timestamp, "ALL", "message",
                    str(lengths), "字段长度不一致", "完整性"
                )
                continue

            # 检查关节名称重复
            if len(set(msg.name)) != len(msg.name):
                add_anomaly(
                    anomalies, timestamp, "ALL", "name",
                    str(msg.name), "关节名称重复", "完整性"
                )
                continue

            actual_joints = set(msg.name)

            # 检查关节集合是否符合预期
            if actual_joints != EXPECTED_JOINTS:
                missing = sorted(EXPECTED_JOINTS - actual_joints)
                extra = sorted(actual_joints - EXPECTED_JOINTS)

                add_anomaly(
                    anomalies, timestamp, "ALL", "joint_names",
                    f"missing={missing}; extra={extra}",
                    "关节名称集合与预期不一致",
                    "完整性"
                )

            record = {
                "timestamp": timestamp,
                "joints": {}
            }

            for i, name in enumerate(msg.name):

                values = {
                    "position": float(msg.position[i]),
                    "velocity": float(msg.velocity[i]),
                    "effort": float(msg.effort[i])
                }

                record["joints"][name] = values

                limits = {
                    "position": POSITION_LIMIT,
                    "velocity": VELOCITY_LIMIT,
                    "effort": EFFORT_LIMIT
                }

                for field, value in values.items():

                    if not math.isfinite(value):
                        add_anomaly(
                            anomalies, timestamp, name, field,
                            value, "NaN或Inf", "数值有效性"
                        )

                    elif abs(value) > limits[field]:
                        add_anomaly(
                            anomalies, timestamp, name, field,
                            value, "超过实验阈值", "数值范围"
                        )

            records.append(record)

    analysis = analyze_records(records)
    anomalies.extend(analysis["anomalies"])
    intervals = analysis["intervals"]

    return {
        "input_path": input_path,
        "records": records,
        "anomalies": anomalies,
        "intervals": intervals
    }


# =========================
# 6. 生成 CSV 报告
# =========================

def write_report(anomalies, output_path):
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "timestamp_ns",
        "joint",
        "field",
        "value",
        "reason",
        "category"
    ]

    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(anomalies)

    return output_path


# =========================
# 7. 输出统计结果
# =========================

def print_summary(result, output_path):
    records = result["records"]
    anomalies = result["anomalies"]
    intervals = result["intervals"]
    input_path = result["input_path"]

    print("========== 机器人数据异常检测 ==========")
    print("文件:", input_path.name)
    print("有效解析消息数量:", len(records))
    print("异常总数量:", len(anomalies))
    print("预期关节数量:", len(EXPECTED_JOINTS))

    if intervals:
        print("消息间隔中位数:", round(median(intervals), 4), "秒")
        print("消息间隔异常阈值:", GAP_LIMIT, "秒")

    print("\n========== 异常分类统计 ==========")

    category_counts = Counter(
        item["category"] for item in anomalies
    )

    if category_counts:
        for category, count in sorted(category_counts.items()):
            print(f"{category}: {count}")
    else:
        print("没有检测到异常")

    print("\n========== 异常详情 ==========")

    for item in anomalies[:20]:
        print(
            item["category"],
            item["joint"],
            item["field"],
            item["value"],
            item["reason"]
        )

    if len(anomalies) > 20:
        print("其余异常请查看 CSV 文件")

    print("\n报告已保存:", output_path)


# =========================
# 8. 命令行入口
# =========================

def main():
    parser = argparse.ArgumentParser(
        description="机器人关节状态数据异常检测工具"
    )

    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="输入 MCAP 文件路径"
    )

    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="输出 CSV 报告路径"
    )

    args = parser.parse_args()

    input_path = args.input
    if not input_path.is_absolute():
        input_path = BASE_DIR / input_path

    output_path = args.output
    if not output_path.is_absolute():
        output_path = BASE_DIR / output_path

    try:
        result = detect_mcap(input_path)
    except FileNotFoundError as exc:
        parser.error(str(exc))

    output_path = write_report(
        result["anomalies"],
        output_path
    )

    print_summary(result, output_path)


if __name__ == "__main__":
    main()

