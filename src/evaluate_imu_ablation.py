"""Compare joint-only and joint-plus-IMU linear regression on matching splits."""
import argparse
import json
from pathlib import Path

import numpy as np


def read_split(directory):
    joint_inputs, imu_inputs, targets, baselines = [], [], [], []
    for path in sorted(directory.glob('*.examples.jsonl')):
        with path.open(encoding='utf-8') as stream:
            for line in stream:
                row = json.loads(line)
                history = row['history']
                names = sorted(row['target_joint_names'])
                joint_features, imu_features = [], []
                for frame in history:
                    joint = frame['joint']
                    indices = [joint['names'].index(name) for name in names]
                    joint_features.extend(joint[field][i]
                                          for i in indices
                                          for field in ('position', 'velocity', 'effort'))
                    imu_features.extend(frame['imu']['angular_velocity_xyz'])
                    imu_features.extend(frame['imu']['linear_acceleration_xyz'])
                joint_inputs.append(joint_features)
                imu_inputs.append(imu_features)
                order = [row['target_joint_names'].index(name) for name in names]
                targets.append([row['target_position'][i] for i in order])
                baselines.append([joint['position'][i] + 0.1 * joint['velocity'][i]
                                  for i in indices])
    if not targets:
        raise ValueError(f'No examples in {directory}')
    return tuple(np.asarray(values) for values in (joint_inputs, imu_inputs, targets, baselines))


def predict(train, targets, validation, *, sample_weight=None):
    mean = np.average(train, axis=0, weights=sample_weight)
    centered = train - mean
    scale = np.sqrt(np.average(centered ** 2, axis=0, weights=sample_weight))
    scale[scale < 1e-12] = 1
    design = centered / scale
    target_mean = np.average(targets, axis=0, weights=sample_weight)
    centered_targets = targets - target_mean
    if sample_weight is not None:
        # Least squares squares residuals, so scale each row by sqrt(weight).
        row_scale = np.sqrt(sample_weight)[:, None]
        design *= row_scale
        centered_targets *= row_scale
    weights = np.linalg.lstsq(design, centered_targets, rcond=1e-10)[0]
    return (validation - mean) / scale @ weights + target_mean


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('examples', type=Path)
    args = parser.parse_args()
    train_joint, train_imu, train_targets, _ = read_split(args.examples / 'train')
    val_joint, val_imu, val_targets, baseline = read_split(args.examples / 'validation')
    predictions = {
        'constant_velocity': baseline,
        'joint_only': predict(train_joint, train_targets, val_joint),
        'joint_plus_imu': predict(np.hstack((train_joint, train_imu)), train_targets,
                                  np.hstack((val_joint, val_imu))),
    }
    print(f'Train: {len(train_targets)}; validation: {len(val_targets)}')
    for name, predicted in predictions.items():
        errors = np.abs(predicted - val_targets)
        print(f'{name}: MAE={errors.mean():.9f} rad; joint_1={errors[:, 0].mean():.9f} rad')


if __name__ == '__main__':
    main()
