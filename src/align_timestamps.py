"""Match joint timestamps to the nearest IMU timestamp."""
from bisect import bisect_left
from statistics import median


def align(joint_times, imu_times, tolerance_ns):
    if tolerance_ns < 0:
        raise ValueError('Tolerance must be nonnegative')
    imu_times = sorted(imu_times)
    for joint_time in joint_times:
        index = bisect_left(imu_times, joint_time)
        candidates = imu_times[max(0, index - 1):index + 1]
        nearest = min(candidates, key=lambda t: (abs(t - joint_time), t), default=None)
        if nearest is not None and abs(nearest - joint_time) > tolerance_ns:
            nearest = None
        yield joint_time, nearest


def main():
    ms = 1_000_000
    duration = 10_000 * ms
    joint_times = range(0, duration, 100 * ms)
    imu_times = range(7 * ms, duration, 20 * ms)
    scenarios = {
        'complete': imu_times,
        'dropout': [t for t in imu_times if not 3_000 * ms <= t < 4_000 * ms],
    }
    for name, timestamps in scenarios.items():
        pairs = list(align(joint_times, timestamps, 15 * ms))
        errors = [abs(imu - joint) / ms for joint, imu in pairs if imu is not None]
        missing = len(pairs) - len(errors)
        print(f'{name}: matched={len(errors)}/{len(pairs)}, '
              f'unmatched={missing / len(pairs):.0%}, '
              f'median={median(errors):g} ms, max={max(errors):g} ms')


if __name__ == '__main__':
    main()
