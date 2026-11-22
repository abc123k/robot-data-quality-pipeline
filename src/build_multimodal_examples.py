"""Build next-position examples from one synchronized sensor recording."""
import argparse
import json
from pathlib import Path

if __package__:
    from .window_aligned_samples import iter_windows
else:
    from window_aligned_samples import iter_windows


def iter_examples(samples):
    for window in iter_windows(samples, window_size=6):
        history, target = window[:-1], window[-1]
        if any(frame['imu_stamp_ns'] >= target['joint_stamp_ns'] for frame in history):
            continue
        yield {
            'history': history,
            'target_joint_stamp_ns': target['joint_stamp_ns'],
            'target_joint_names': target['joint']['names'],
            'target_position': target['joint']['position'],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('samples', type=Path, help='Aligned JSONL from one MCAP')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    count = 0
    with args.samples.open(encoding='utf-8') as source, args.output.open('x', encoding='utf-8') as output:
        for example in iter_examples(json.loads(line) for line in source):
            output.write(json.dumps(example, allow_nan=False) + '\n')
            count += 1
    print(f'Exported {count} examples to {args.output}')


if __name__ == '__main__':
    main()
