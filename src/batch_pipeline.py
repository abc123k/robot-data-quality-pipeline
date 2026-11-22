"""Batch JointState quality checks; run from the project root."""
import argparse
import csv
import hashlib
import json
import logging
from pathlib import Path

try:
    from .detect_anomalies import detect_mcap, write_report
except ImportError:
    from detect_anomalies import detect_mcap, write_report

LOGGER = logging.getLogger(__name__)
FIELDS = ['input_path', 'status', 'record_count', 'anomaly_count', 'report_path', 'error', 'sha256']


def compute_sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def write_csv(path, rows):
    with path.open('w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def run_batch(input_dir, output_dir):
    input_dir = Path(input_dir).resolve()
    output_dir = Path(output_dir).resolve()
    if not input_dir.is_dir():
        raise NotADirectoryError(f'Input directory does not exist: {input_dir}')
    files = sorted(p for p in input_dir.rglob('*.mcap') if p.is_file())
    if not files:
        raise ValueError(f'No MCAP files found: {input_dir}')
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in files:
        relative = path.relative_to(input_dir)
        row = dict(input_path=relative.as_posix(), status='ERROR', record_count=None,
                   anomaly_count=None, report_path='', error='', sha256='')
        try:
            row['sha256'] = compute_sha256(path)
            result = detect_mcap(path)
            count = len(result['anomalies'])
            records = len(result['records'])
            status = 'ANOMALY_DETECTED' if count else ('PASS' if records else 'NOT_APPLICABLE')
            report = Path('files') / relative.parent / (relative.name + '.anomalies.csv')
            write_report(result['anomalies'], output_dir / report)
            row.update(status=status, record_count=records, anomaly_count=count,
                       report_path=report.as_posix())
        except Exception as exc:
            row['error'] = f'{type(exc).__name__}: {exc}'
            LOGGER.error('%s: %s', relative, row['error'])
        rows.append(row)
        LOGGER.info('%s: %s', relative, row['status'])
    write_csv(output_dir / 'batch_summary.csv', rows)
    write_csv(output_dir / 'failed_files.csv', [r for r in rows if r['status'] == 'ERROR'])
    paths_by_digest = {}
    for row in rows:
        if row['sha256']:
            paths_by_digest.setdefault(row['sha256'], []).append(row['input_path'])

    summary = {
        'input_dir': str(input_dir), 'file_count': len(rows),
        'unique_content_count': len(paths_by_digest),
        'duplicate_groups': [
            {'sha256': digest, 'input_paths': paths}
            for digest, paths in paths_by_digest.items() if len(paths) > 1
        ],
        'status_counts': {s: sum(r['status'] == s for r in rows) for s in
                          ['PASS', 'ANOMALY_DETECTED', 'NOT_APPLICABLE', 'ERROR']},
        'files': rows,
    }
    (output_dir / 'batch_summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-dir', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    try:
        summary = run_batch(args.input_dir, args.output_dir)
    except Exception as exc:
        LOGGER.error('%s: %s', type(exc).__name__, exc)
        return 2
    print(json.dumps(summary['status_counts'], ensure_ascii=False))
    return 2 if summary['status_counts']['ERROR'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
