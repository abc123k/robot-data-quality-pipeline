"""Compare position and constant-velocity baselines on the validation split."""
import argparse

if __package__:
    from .prediction_dataset import FEATURE_ORDER, JOINT_ORDER, iter_examples
else:
    from prediction_dataset import FEATURE_ORDER, JOINT_ORDER, iter_examples


def evaluate(manifest, horizon_seconds=0.0):
    joint_errors = [0.0] * len(JOINT_ORDER)
    feature_count = len(FEATURE_ORDER)
    position_offset = FEATURE_ORDER.index('position')
    velocity_offset = FEATURE_ORDER.index('velocity')
    count = 0
    for _, history, target in iter_examples(manifest, 'validation'):
        for index, actual in enumerate(target):
            offset = index * feature_count
            position = history[-1][offset + position_offset]
            velocity = history[-1][offset + velocity_offset]
            predicted = position + velocity * horizon_seconds
            joint_errors[index] += abs(predicted - actual)
        count += 1
    if not count:
        raise ValueError('Validation split contains no prediction examples')
    return count, [error / count for error in joint_errors]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest')
    args = parser.parse_args()
    count, errors = evaluate(args.manifest)
    _, velocity_errors = evaluate(args.manifest, horizon_seconds=0.1)
    print(f'Validation examples: {count}')
    print(f'Overall MAE: {sum(errors) / len(errors):.6f} rad')
    print(f'Constant-velocity MAE (0.1 s): {sum(velocity_errors) / len(velocity_errors):.6f} rad')
    for joint, position_error, velocity_error in zip(JOINT_ORDER, errors, velocity_errors):
        print(f'{joint}: {position_error:.6f} -> {velocity_error:.6f} rad')


if __name__ == '__main__':
    main()
