"""Test whether IMU helps when joint_1 observations are degraded."""
import argparse
from pathlib import Path

import numpy as np

if __package__:
    from .evaluate_imu_ablation import predict, read_split
else:
    from evaluate_imu_ablation import predict, read_split


def degrade_joint_one(features, *, resolution_rad, missing_velocity):
    degraded = features.copy().reshape(len(features), 5, 6, 3)
    if resolution_rad is not None:
        positions = degraded[:, :, 0, 0]
        positions[:] = np.round(positions / resolution_rad) * resolution_rad
    if missing_velocity:
        degraded[:, :, 0, 1] = 0.0  # Uniform fill value for the unavailable velocity.
    return degraded.reshape(features.shape)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('examples', type=Path)
    args = parser.parse_args()
    train_joint, train_imu, train_targets, _ = read_split(args.examples / 'train')
    val_joint, val_imu, val_targets, _ = read_split(args.examples / 'validation')
    print(f'Train: {len(train_targets)}; validation: {len(val_targets)}')
    conditions = (
        ('clean', None, False),
        ('missing_velocity', None, True),
        ('coarse_position', 0.02, False),
        ('both', 0.02, True),
    )
    for name, resolution, missing_velocity in conditions:
        options = {'resolution_rad': resolution, 'missing_velocity': missing_velocity}
        train = degrade_joint_one(train_joint, **options)
        val = degrade_joint_one(val_joint, **options)
        for model, train_input, val_input in (
            ('joint_only', train, val),
            ('joint_plus_imu', np.hstack((train, train_imu)), np.hstack((val, val_imu))),
        ):
            errors = np.abs(predict(train_input, train_targets, val_input) - val_targets)
            print(f'{name} {model}: joint_1 MAE={errors[:, 0].mean():.9f} rad; '
                  f'overall MAE={errors.mean():.9f} rad')


    print('Train clean; validate with both degradations')
    degraded_val = degrade_joint_one(val_joint, resolution_rad=0.02, missing_velocity=True)
    for name, train_input, val_input in (
        ('joint_only', train_joint, degraded_val),
        ('joint_plus_imu', np.hstack((train_joint, train_imu)),
         np.hstack((degraded_val, val_imu))),
    ):
        errors = np.abs(predict(train_input, train_targets, val_input) - val_targets)
        print(f'{name}: joint_1 MAE={errors[:, 0].mean():.9f} rad; '
              f'overall MAE={errors.mean():.9f} rad')


    print('Joint + IMU: sweep degraded training weight')
    degraded_train = degrade_joint_one(train_joint, resolution_rad=0.02, missing_velocity=True)
    clean_inputs = np.hstack((train_joint, train_imu))
    degraded_inputs = np.hstack((degraded_train, train_imu))
    clean_validation = np.hstack((val_joint, val_imu))
    degraded_validation = np.hstack((degraded_val, val_imu))
    both_validation = np.vstack((clean_validation, degraded_validation))
    mixed_inputs = np.vstack((clean_inputs, degraded_inputs))
    mixed_targets = np.vstack((train_targets, train_targets))
    for percent in (0, 1, 5, 10, 15, 25, 50, 75, 100):
        fraction = percent / 100
        weights = np.repeat([1 - fraction, fraction], len(train_targets))
        predictions = predict(mixed_inputs, mixed_targets, both_validation, sample_weight=weights)
        clean_predictions, degraded_predictions = np.split(predictions, 2)
        clean_mae = np.mean(np.abs(clean_predictions[:, 0] - val_targets[:, 0]))
        degraded_mae = np.mean(np.abs(degraded_predictions[:, 0] - val_targets[:, 0]))
        print(f'{percent}%: clean={clean_mae:.9f} rad; degraded={degraded_mae:.9f} rad')


if __name__ == '__main__':
    main()
