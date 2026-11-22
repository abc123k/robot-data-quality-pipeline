"""Report offline nearest-neighbor alignment for ROS 2 JointState and Imu."""
import argparse
from bisect import bisect_left
import csv
import json
from pathlib import Path
from statistics import median
import struct

from mcap.reader import make_reader


def read_stamps(path, topics):
    stamps = {topic: [] for topic in topics}
    with path.open('rb') as stream:
        for schema, channel, message in make_reader(stream).iter_messages(topics=list(topics)):
            topic = channel.topic
            if schema is None or schema.name != topics[topic] or channel.message_encoding != 'cdr':
                raise ValueError(f'Unexpected ROS 2 schema or encoding for {topic}')
            # Both message types begin with Header.stamp in plain CDR.
            data = message.data
            endian = {b'\x00\x00': '>', b'\x00\x01': '<'}.get(data[:2])
            if endian is None or len(data) < 12:
                raise ValueError(f'Invalid or unsupported CDR header for {topic}')
            seconds, nanoseconds = struct.unpack_from(endian + 'iI', data, 4)
            if not 0 <= nanoseconds < 1_000_000_000 or (seconds == nanoseconds == 0):
                raise ValueError(f'Invalid or unset sampling timestamp for {topic}')
            stamps[topic].append(seconds * 1_000_000_000 + nanoseconds)
    return stamps


def match(joint_times, imu_times, tolerance_ns):
    if tolerance_ns < 0 or not joint_times:
        raise ValueError('Require a nonnegative tolerance and at least one joint message')
    imu_times = sorted(imu_times)
    for stamp in joint_times:
        index = bisect_left(imu_times, stamp)
        candidates = imu_times[max(0, index - 1):index + 1]
        nearest = min(candidates, key=lambda time: (abs(time - stamp), time), default=None)
        delta = None if nearest is None else nearest - stamp
        if delta is None or abs(delta) > tolerance_ns:
            yield stamp, None, None
        else:
            yield stamp, nearest, delta


def summarize(joint_times, imu_times, tolerance_ns, *, csv_path=None):
    pairs = list(match(joint_times, imu_times, tolerance_ns))
    if csv_path is not None:
        with csv_path.open('x', encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['joint_stamp_ns', 'imu_stamp_ns', 'imu_minus_joint_ns', 'matched'])
            for joint, imu, delta in pairs:
                writer.writerow([joint, imu, delta, int(delta is not None)])
    errors = [abs(delta) / 1_000_000 for _, _, delta in pairs if delta is not None]
    unmatched = len(joint_times) - len(errors)
    return {
        'joint_messages': len(joint_times),
        'imu_messages': len(imu_times),
        'matched': len(errors),
        'unmatched': unmatched,
        'unmatched_fraction': unmatched / len(joint_times),
        'median_error_ms': median(errors) if errors else None,
        'max_error_ms': max(errors, default=None),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mcap', type=Path)
    parser.add_argument('--joint-topic', default='/joint_states')
    parser.add_argument('--imu-topic', default='/imu')
    parser.add_argument('--tolerance-ms', type=int, default=15)
    parser.add_argument('--pairs-csv', type=Path)
    args = parser.parse_args()
    if args.joint_topic == args.imu_topic:
        parser.error('Joint and IMU topics must differ')
    topics = {args.joint_topic: 'sensor_msgs/msg/JointState',
              args.imu_topic: 'sensor_msgs/msg/Imu'}
    stamps = read_stamps(args.mcap, topics)
    report = summarize(stamps[args.joint_topic], stamps[args.imu_topic],
                       args.tolerance_ms * 1_000_000, csv_path=args.pairs_csv)
    print(json.dumps({'tolerance_ms': args.tolerance_ms, **report}, indent=2))


if __name__ == '__main__':
    main()
