import csv
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import batch_pipeline as batch


def test_batch_statuses_collision_and_failure_isolation(tmp_path, monkeypatch):
    inputs = tmp_path / 'inputs'
    for name in ['a/same.mcap', 'b/same.mcap', 'empty.mcap', 'bad.mcap', 'z.mcap']:
        path = inputs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    def detect(path):
        if path.name == 'bad.mcap':
            raise ValueError('broken MCAP')
        anomaly = dict(timestamp_ns=1, joint='joint_1', field='position',
                       value=1, reason='test', category='range')
        return {'records': [] if path.name == 'empty.mcap' else [{}],
                'anomalies': [anomaly] if path.parent.name == 'b' else []}

    monkeypatch.setattr(batch, 'detect_mcap', detect)
    output = tmp_path / 'output'
    summary = batch.run_batch(inputs, output)
    assert summary['status_counts'] == dict(PASS=2, ANOMALY_DETECTED=1, NOT_APPLICABLE=1, ERROR=1)
    assert (output / 'files/a/same.mcap.anomalies.csv').is_file()
    assert (output / 'files/b/same.mcap.anomalies.csv').is_file()
    assert (output / 'files/z.mcap.anomalies.csv').is_file()
    with (output / 'failed_files.csv').open(encoding='utf-8-sig') as stream:
        failures = list(csv.DictReader(stream))
    assert len(failures) == 1
    assert failures[0]['input_path'] == 'bad.mcap'
    assert 'broken MCAP' in failures[0]['error']
    assert json.loads((output / 'batch_summary.json').read_text()) == summary
    assert batch.main(['--input-dir', str(inputs), '--output-dir', str(output)]) == 2


def test_invalid_or_empty_directory(tmp_path):
    with pytest.raises(NotADirectoryError):
        batch.run_batch(tmp_path / 'missing', tmp_path / 'out')
    with pytest.raises(ValueError, match='No MCAP'):
        batch.run_batch(tmp_path, tmp_path / 'out')


def test_real_corrupt_file(tmp_path):
    inputs = tmp_path / 'inputs'
    inputs.mkdir()
    (inputs / 'broken.mcap').write_bytes(b'not an mcap')
    summary = batch.run_batch(inputs, tmp_path / 'out')
    assert summary['status_counts']['ERROR'] == 1
    assert summary['files'][0]['error']
