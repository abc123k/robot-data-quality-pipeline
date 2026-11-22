"""Build examples for one-step joint position prediction."""
import argparse

if __package__:
    from .detect_anomalies import EXPECTED_JOINTS
    from .window_dataset import iter_windows
else:
    from detect_anomalies import EXPECTED_JOINTS
    from window_dataset import iter_windows


JOINT_ORDER = tuple(sorted(EXPECTED_JOINTS))
FEATURE_ORDER = ('position', 'velocity', 'effort')


def iter_examples(manifest, split, history_size=5, stride=1):
    if history_size < 1:
        raise ValueError('History size must be positive')

    for path, window in iter_windows(manifest, split, history_size + 1, stride):
        history = [
            [frame['joints'][joint][field]
             for joint in JOINT_ORDER for field in FEATURE_ORDER]
            for frame in window[:-1]
        ]
        target_frame = window[-1]
        target = [target_frame['joints'][joint]['position'] for joint in JOINT_ORDER]
        yield path, history, target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest')
    parser.add_argument('split', choices=['train', 'validation'])
    args = parser.parse_args()
    count = sum(1 for _ in iter_examples(args.manifest, args.split))
    print(f'{args.split}: {count} examples')


if __name__ == '__main__':
    main()
