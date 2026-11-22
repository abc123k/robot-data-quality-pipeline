"""Load one JointState recording per group from a dataset split manifest."""
import argparse
import json
from pathlib import Path

if __package__:
    from .detect_anomalies import detect_mcap
else:
    from detect_anomalies import detect_mcap


def iter_recordings(manifest_path, split):
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    input_dir = Path(manifest['input_dir'])
    for group in manifest[split]:
        relative_path = group['representative_path']
        result = detect_mcap(input_dir / relative_path)
        if not result['records'] or result['anomalies']:
            raise ValueError(f'Recording no longer passes quality checks: {relative_path}')
        yield relative_path, result['records']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('split', choices=['train', 'validation'])
    args = parser.parse_args()
    for path, records in iter_recordings(args.manifest, args.split):
        print(f'{path}: {len(records)} JointState records')


if __name__ == '__main__':
    main()
