"""Run the multimodal sample audit before evaluating fault severity."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / 'reports/synthetic_joint_imu'
HOLDOUT = ROOT / 'reports/synthetic_joint_imu_holdout'
MANIFEST = REPORTS / 'dataset_split.json'


def run_script(name, *args):
    command = [sys.executable, str(ROOT / 'src' / name), *(str(arg) for arg in args)]
    return subprocess.check_output(command, cwd=ROOT, text=True, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New JSON report path')
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f'Output already exists: {args.output}')

    audit = json.loads(run_script(
        'audit_multimodal_dataset.py', MANIFEST, REPORTS / 'examples',
        ROOT / 'data/synthetic_joint_imu_holdout', HOLDOUT, '--rebuild',
    ))
    evaluation = json.loads(run_script(
        'evaluate_fault_severity.py', REPORTS / 'examples/train', HOLDOUT, '--json',
    ))
    print(f"Evaluated {len(evaluation['metrics'])} model and input combinations")
    report = {
        'python': sys.version.split()[0],
        'numpy': np.__version__,
        'manifest': str(MANIFEST),
        'manifest_sha256': hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        'audit': audit,
        'evaluation': evaluation,
    }
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2, ensure_ascii=False)
        output.write('\n')
    print(f'Saved run report to {args.output}')


if __name__ == '__main__':
    main()
