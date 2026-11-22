"""Build windows of synchronized sensor samples within one recording."""
import argparse
from collections import deque
import json
from pathlib import Path


def iter_windows(samples, window_size=5, max_gap_ns=150_000_000):
    if window_size < 1 or max_gap_ns < 1:
        raise ValueError('Window size and maximum gap must be positive')
    window = deque(maxlen=window_size)
    previous = None
    for sample in samples:
        stamp = sample['joint_stamp_ns']
        if previous is not None:
            gap = stamp - previous
            if gap <= 0:
                raise ValueError('Joint timestamps must be strictly increasing')
            if gap > max_gap_ns:
                window.clear()
        window.append(sample)
        previous = stamp
        if len(window) == window_size:
            yield list(window)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('samples', type=Path, help='JSONL from one MCAP recording')
    parser.add_argument('output', type=Path)
    parser.add_argument('--window-size', type=int, default=5)
    parser.add_argument('--max-gap-ms', type=int, default=150)
    args = parser.parse_args()
    if args.window_size < 1 or args.max_gap_ms < 1:
        parser.error('Window size and maximum gap must be positive')

    count = 0
    with args.samples.open(encoding='utf-8') as source, args.output.open('x', encoding='utf-8') as output:
        samples = (json.loads(line) for line in source)
        for window in iter_windows(samples, args.window_size, args.max_gap_ms * 1_000_000):
            output.write(json.dumps(window, allow_nan=False) + '\n')
            count += 1
    print(f'Exported {count} windows to {args.output}')


if __name__ == '__main__':
    main()
