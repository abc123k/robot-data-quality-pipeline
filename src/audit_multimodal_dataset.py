"""Audit MCAP content and per-recording examples before model evaluation."""
import argparse
import hashlib
from itertools import zip_longest
import json
from pathlib import Path


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_examples(mcap_path, examples_path):
    # Load ROS only when rebuilding samples.
    if __package__:
        from .build_multimodal_examples import iter_examples
        from .export_aligned_samples import iter_samples, read_messages
    else:
        from build_multimodal_examples import iter_examples
        from export_aligned_samples import iter_samples, read_messages

    joints, imus = read_messages(mcap_path)
    rebuilt = iter_examples(iter_samples(joints, imus, 15_000_000))
    with examples_path.open(encoding='utf-8') as stream:
        saved = (json.loads(line) for line in stream)
        for line_number, (actual, expected) in enumerate(zip_longest(saved, rebuilt), 1):
            if actual != expected:
                raise ValueError(f'{examples_path}:{line_number}: differs from rebuilt MCAP sample')


def audit_split(name, recordings, examples_dir, seen, *, rebuild=False):
    report = []
    expected_names = set()
    for path, expected_hash in recordings:
        actual_hash = digest(path)
        if expected_hash is not None and actual_hash != expected_hash:
            raise ValueError(f'{path}: SHA-256 differs from the split manifest')
        if actual_hash in seen:
            raise ValueError(f'{path}: repeated recording content, already listed at {seen[actual_hash]}')
        seen[actual_hash] = path
        filename = path.stem + '.examples.jsonl'
        if filename in expected_names:
            raise ValueError(f'{name}: duplicate sample filename {filename}')
        expected_names.add(filename)
        count = 0
        previous = None
        with (examples_dir / filename).open(encoding='utf-8') as stream:
            for count, line in enumerate(stream, 1):
                row = json.loads(line)
                history = row['history']
                target = row['target_joint_stamp_ns']
                stamps = [frame['joint_stamp_ns'] for frame in history] + [target]
                if len(history) != 5 or any(not 0 < b - a <= 150_000_000
                                             for a, b in zip(stamps, stamps[1:])):
                    raise ValueError(f'{filename}:{count}: invalid history or time gap')
                if previous is not None and target <= previous:
                    raise ValueError(f'{filename}:{count}: target timestamps out of order')
                if any(frame['imu_stamp_ns'] >= target for frame in history):
                    raise ValueError(f'{filename}:{count}: IMU input reaches target time')
                previous = target
        if count == 0:
            raise ValueError(f'{filename}: no prediction samples')
        if rebuild:
            verify_examples(path, examples_dir / filename)
        report.append({'mcap': str(path), 'sha256': actual_hash, 'examples': count})
    if not report or expected_names != {p.name for p in examples_dir.glob('*.examples.jsonl')}:
        raise ValueError(f'{name}: sample files do not match the recording list')
    return {'recordings': len(report), 'examples': sum(row['examples'] for row in report),
            'rebuild_verified': rebuild, 'files': report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('examples', type=Path)
    parser.add_argument('holdout_mcap', type=Path)
    parser.add_argument('holdout_examples', type=Path)
    parser.add_argument('--rebuild', action='store_true',
                        help='Rebuild every example from MCAP with the default 15 ms alignment tolerance')
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    root = Path(manifest['input_dir'])
    seen = {}
    report = {}
    for split in ('train', 'validation'):
        recordings = [(root / row['representative_path'], row['sha256']) for row in manifest[split]]
        report[split] = audit_split(split, recordings, args.examples / split, seen, rebuild=args.rebuild)
    holdout = [(path, None) for path in sorted(args.holdout_mcap.glob('*.mcap'))]
    report['holdout'] = audit_split('holdout', holdout, args.holdout_examples, seen, rebuild=args.rebuild)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
