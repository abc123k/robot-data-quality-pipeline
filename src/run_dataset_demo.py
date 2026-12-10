"""Generate a small ROS 2 MCAP dataset and run the data pipeline end to end."""
import argparse
import json
import math
from pathlib import Path
import random

from ament_index_python.packages import get_package_share_directory
from mcap.writer import Writer
from rclpy.serialization import serialize_message
from sensor_msgs.msg import Imu, JointState

from .audit_multimodal_dataset import audit_split
from .batch_pipeline import run_batch
from .build_multimodal_examples import iter_examples
from .export_aligned_samples import iter_samples, read_messages
from .split_dataset import split_dataset


def message_definition(message_name, dependencies):
    sections = []
    for name in (message_name, *dependencies):
        package, message = name.split('/')
        path = Path(get_package_share_directory(package)) / 'msg' / f'{message}.msg'
        body = path.read_text(encoding='utf-8').strip()
        sections.append(body if name == message_name else f'MSG: {name}\n{body}')
    return ('\n' + '=' * 80 + '\n').join(sections).encode('utf-8')


def write_recording(path, seed, *, inject_fault=False):
    rng = random.Random(seed)
    phases = [rng.uniform(0, math.tau) for _ in range(6)]
    frequencies = [rng.uniform(0.7, 1.2) for _ in phases]
    joint = JointState()
    joint.name = [f'joint_{i + 1}' for i in range(6)]
    joint.effort = [0.0] * 6
    imu = Imu()
    imu.header.frame_id = 'simulated_joint_1_imu'
    imu.orientation_covariance[0] = -1.0
    imu.linear_acceleration.z = 9.81
    start_ns = (1_800_000_000 + seed * 10) * 1_000_000_000

    with path.open('xb') as stream:
        writer = Writer(stream)
        writer.start(profile='ros2')
        header_deps = ('std_msgs/Header', 'builtin_interfaces/Time')
        joint_schema = writer.register_schema(
            'sensor_msgs/msg/JointState', 'ros2msg',
            message_definition('sensor_msgs/JointState', header_deps),
        )
        imu_schema = writer.register_schema(
            'sensor_msgs/msg/Imu', 'ros2msg',
            message_definition('sensor_msgs/Imu',
                               (*header_deps, 'geometry_msgs/Quaternion', 'geometry_msgs/Vector3')),
        )
        joint_channel = writer.register_channel('/joint_states', 'cdr', joint_schema)
        imu_channel = writer.register_channel('/imu', 'cdr', imu_schema)

        def add(channel, message, offset_ms):
            stamp = start_ns + offset_ms * 1_000_000
            message.header.stamp.sec, message.header.stamp.nanosec = divmod(stamp, 1_000_000_000)
            writer.add_message(channel, stamp, serialize_message(message), stamp)

        for frame in range(60):
            offset = frame * 100
            angles = [w * offset / 1000 + p for w, p in zip(frequencies, phases)]
            joint.position = [0.3 * math.sin(angle) for angle in angles]
            joint.velocity = [0.3 * w * math.cos(angle) for w, angle in zip(frequencies, angles)]
            if inject_fault and frame == 30:
                joint.position[0] = 0.8
            add(joint_channel, joint, offset)
            for imu_offset in range(offset + 7, offset + 100, 20):
                w = frequencies[0]
                imu.angular_velocity.z = 0.3 * w * math.cos(w * imu_offset / 1000 + phases[0])
                add(imu_channel, imu, imu_offset)
        writer.finish()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def prepare_split(name, recordings, example_dir, seen):
    example_dir.mkdir(parents=True)
    for recording, _ in recordings:
        joints, imus = read_messages(recording)
        aligned = iter_samples(joints, imus, 15_000_000)
        path = example_dir / f'{recording.stem}.examples.jsonl'
        with path.open('x', encoding='utf-8') as stream:
            for example in iter_examples(aligned):
                stream.write(json.dumps(example, allow_nan=False) + '\n')
    return audit_split(name, recordings, example_dir, seen, rebuild=True)


def run_demo(output):
    output = output.resolve()
    output.mkdir()
    pool = output / 'recordings'
    pool.mkdir()
    for seed in range(1, 5):
        write_recording(pool / f'episode_{seed:02d}.mcap', seed)
    write_recording(pool / 'position_fault.mcap', 5, inject_fault=True)
    holdout = output / 'holdout_recordings'
    holdout.mkdir()
    write_recording(holdout / 'holdout_01.mcap', 6)

    summary = run_batch(pool, output / 'quality')
    statuses = {row['input_path']: row['status'] for row in summary['files']}
    expected = {f'episode_{seed:02d}.mcap': 'PASS' for seed in range(1, 5)}
    expected['position_fault.mcap'] = 'ANOMALY_DETECTED'
    if statuses != expected:
        raise ValueError(f'Unexpected demo quality statuses: {statuses}')
    holdout_summary = run_batch(holdout, output / 'holdout_quality')
    if holdout_summary['status_counts']['PASS'] != 1:
        raise ValueError('Demo holdout recording did not pass quality checks')

    manifest = split_dataset(summary)
    write_json(output / 'dataset_split.json', manifest)
    seen = {}
    audit = {}
    for name in ('train', 'validation'):
        recordings = [(pool / row['representative_path'], row['sha256']) for row in manifest[name]]
        audit[name] = prepare_split(name, recordings, output / 'examples' / name, seen)
    holdout_row, = holdout_summary['files']
    audit['holdout'] = prepare_split(
        'holdout', [(holdout / holdout_row['input_path'], holdout_row['sha256'])],
        output / 'examples' / 'holdout', seen,
    )
    write_json(output / 'dataset_audit.json', audit)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New output directory with an existing parent')
    args = parser.parse_args()
    try:
        audit = run_demo(args.output)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Demo failed: {exc}\n')
    for split, result in audit.items():
        print(f"{split}: {result['recordings']} recordings, {result['examples']} verified examples")
    print(f'Audit report: {args.output / "dataset_audit.json"}')


if __name__ == '__main__':
    main()
