"""Export synchronized JointState and IMU readings as JSON Lines."""
import argparse
import json
from pathlib import Path

from mcap.reader import make_reader
from rclpy.serialization import deserialize_message
from sensor_msgs.msg import Imu, JointState

if __package__:
    from .align_mcap import match
else:
    from align_mcap import match


def read_messages(path):
    types = {'/joint_states': JointState, '/imu': Imu}
    streams = {topic: {} for topic in types}
    with path.open('rb') as stream:
        for schema, channel, message in make_reader(stream).iter_messages(topics=list(types)):
            cls = types[channel.topic]
            if (schema is None or schema.name != f'sensor_msgs/msg/{cls.__name__}'
                    or channel.message_encoding != 'cdr'):
                raise ValueError(f'Unexpected message type or encoding on {channel.topic}')
            decoded = deserialize_message(message.data, cls)
            stamp = decoded.header.stamp
            timestamp = stamp.sec * 1_000_000_000 + stamp.nanosec
            if not 0 <= stamp.nanosec < 1_000_000_000 or timestamp == 0:
                raise ValueError(f'Invalid sampling timestamp on {channel.topic}')
            if timestamp in streams[channel.topic]:
                raise ValueError(f'Duplicate sampling timestamp on {channel.topic}: {timestamp}')
            streams[channel.topic][timestamp] = decoded
    return streams['/joint_states'], streams['/imu']


def iter_samples(joints, imus, tolerance_ns):
    imu_times = sorted(imus)
    for joint_time, imu_time, delta in match(sorted(joints), imu_times, tolerance_ns):
        if imu_time is None or not imu_times[0] <= joint_time <= imu_times[-1]:
            continue
        joint = joints[joint_time]
        imu = imus[imu_time]
        yield {
            'joint_stamp_ns': joint_time,
            'imu_stamp_ns': imu_time,
            'imu_minus_joint_ns': delta,
            'joint': {'names': list(joint.name), 'position': list(joint.position),
                      'velocity': list(joint.velocity), 'effort': list(joint.effort)},
            'imu': {'frame_id': imu.header.frame_id,
                    'angular_velocity_xyz': [imu.angular_velocity.x, imu.angular_velocity.y, imu.angular_velocity.z],
                    'linear_acceleration_xyz': [imu.linear_acceleration.x, imu.linear_acceleration.y,
                                                imu.linear_acceleration.z]},
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mcap', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--tolerance-ms', type=int, default=15)
    args = parser.parse_args()
    joints, imus = read_messages(args.mcap)
    with args.output.open('x', encoding='utf-8') as stream:
        count = 0
        for sample in iter_samples(joints, imus, args.tolerance_ms * 1_000_000):
            stream.write(json.dumps(sample, allow_nan=False) + '\n')
            count += 1
    print(f'Exported {count}/{len(joints)} joint messages to {args.output}')


if __name__ == '__main__':
    main()
