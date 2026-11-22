"""Build fixed-length JointState windows within individual recordings."""
import argparse

if __package__:
    from .load_dataset import iter_recordings
else:
    from load_dataset import iter_recordings


def iter_windows(manifest, split, window_size=5, stride=1):
    if window_size < 1 or stride < 1:
        raise ValueError('Window size and stride must be positive')
    for path, records in iter_recordings(manifest, split):
        for start in range(0, len(records) - window_size + 1, stride):
            yield path, records[start:start + window_size]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest')
    parser.add_argument('split', choices=['train', 'validation'])
    parser.add_argument('--window-size', type=int, default=5)
    parser.add_argument('--stride', type=int, default=1)
    args = parser.parse_args()
    if args.window_size < 1 or args.stride < 1:
        parser.error('Window size and stride must be positive')
    count = sum(1 for _ in iter_windows(
        args.manifest, args.split, args.window_size, args.stride))
    print(f'{args.split}: {count} windows')


if __name__ == '__main__':
    main()
