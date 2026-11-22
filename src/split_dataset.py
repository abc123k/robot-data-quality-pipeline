"""Split quality-approved MCAP paths by exact file content."""
import argparse
import json
import random
from collections import defaultdict
from pathlib import Path


def split_dataset(summary, validation_fraction=0.2, seed=42):
    if not 0 < validation_fraction < 1:
        raise ValueError('Validation fraction must be between 0 and 1')
    groups = defaultdict(list)
    for row in summary['files']:
        if row['status'] != 'PASS':
            continue
        digest = row.get('sha256')
        if not digest:
            raise ValueError(f"Missing SHA-256 for {row['input_path']}")
        groups[digest].append(row['input_path'])
    digests = sorted(groups)
    if len(digests) < 2:
        raise ValueError('At least two unique PASS files are required')
    random.Random(seed).shuffle(digests)
    validation_count = max(1, min(len(digests) - 1, round(len(digests) * validation_fraction)))

    def entries(selected):
        result = []
        for digest in selected:
            paths = sorted(groups[digest])
            result.append({
                'sha256': digest,
                'representative_path': paths[0],
                'input_paths': paths,
            })
        return result

    return {
        'input_dir': summary['input_dir'],
        'seed': seed,
        'validation_fraction': validation_fraction,
        'train': entries(digests[validation_count:]),
        'validation': entries(digests[:validation_count]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--validation-fraction', type=float, default=0.2)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    try:
        summary = json.loads(args.summary.read_text(encoding='utf-8'))
        split = split_dataset(summary, args.validation_fraction, args.seed)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(split, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
