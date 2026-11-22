"""Compare augmentation weights and severity coverage on fixed test scenarios."""
import argparse
import json
from pathlib import Path

import numpy as np

if __package__:
    from .evaluate_degraded_joint import degrade_joint_one
    from .evaluate_imu_ablation import predict, read_split
else:
    from evaluate_degraded_joint import degrade_joint_one
    from evaluate_imu_ablation import predict, read_split


def evaluate(train_dir, test_dir):
    train_joint, train_imu, train_y, _ = read_split(train_dir)
    test_joint, test_imu, test_y, _ = read_split(test_dir)
    train_fault = degrade_joint_one(train_joint, resolution_rad=0.02, missing_velocity=True)
    training = np.hstack((np.vstack((train_joint, train_fault)), np.vstack((train_imu, train_imu))))
    targets = np.vstack((train_y, train_y))

    resolutions = (0.01, 0.02, 0.04, 0.08)
    scenarios = [test_joint] + [
        degrade_joint_one(test_joint, resolution_rad=resolution, missing_velocity=True)
        for resolution in resolutions
    ]
    test = np.hstack((np.vstack(scenarios), np.vstack([test_imu] * len(scenarios))))
    mixed_faults = [
        degrade_joint_one(train_joint, resolution_rad=resolution, missing_velocity=True)
        for resolution in resolutions
    ]
    mixed_training = np.hstack((
        np.vstack([train_joint, *mixed_faults]),
        np.vstack([train_imu] * (1 + len(mixed_faults))),
    ))
    mixed_targets = np.tile(train_y, (1 + len(mixed_faults), 1))
    mixed_weights = [0.99] + [0.01 / len(mixed_faults)] * len(mixed_faults)
    configurations = (
        ('single_1pct', training, targets, [0.99, 0.01]),
        ('single_25pct', training, targets, [0.75, 0.25]),
        ('mixed_1pct', mixed_training, mixed_targets, mixed_weights),
    )
    metrics = []
    for model, inputs, labels, weights in configurations:
        sample_weight = np.repeat(weights, len(train_y))
        predictions = predict(inputs, labels, test, sample_weight=sample_weight)
        for step, block in zip((None, *resolutions), np.split(predictions, len(scenarios))):
            metrics.append({
                'model': model,
                'position_step_rad': step,
                'velocity_missing': step is not None,
                'joint': 'joint_1',
                'examples': len(test_y),
                'mae_rad': float(np.abs(block[:, 0] - test_y[:, 0]).mean()),
            })
    return {'train_examples': len(train_y), 'metrics': metrics}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('train', type=Path)
    parser.add_argument('test', type=Path)
    parser.add_argument('--json', action='store_true', help='Print structured metrics')
    args = parser.parse_args()
    report = evaluate(args.train, args.test)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
        return
    print(f"Train: {report['train_examples']}")
    for row in report['metrics']:
        print(f"{row['model']} step={row['position_step_rad']} "
              f"n={row['examples']}: MAE={row['mae_rad']:.9f} rad")


if __name__ == '__main__':
    main()
