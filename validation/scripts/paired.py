"""Purpose: Compare the sensitivity of two methods on the same records.
Inputs:  counts of RCT reports.  Outputs: functions only.  Depends: Python 3.12 standard library."""
import math

from benchmark import Z_95

MARGIN = 0.02
BISECTIONS = 200


def tango_interval(first_only, second_only, total):
    """95% score interval for the difference between paired proportions, first minus second (Tango, Stat Med 1998)."""

    def statistic(delta):
        linear = -first_only - second_only + (2 * total - first_only + second_only) * delta
        constant = -second_only * delta * (1 - delta)
        discordance = (math.sqrt(max(0.0, linear * linear - 8 * total * constant)) - linear) / (4 * total)
        variance = total * (2 * discordance + delta * (1 - delta))
        gap = first_only - second_only - total * delta
        if abs(gap) < 1e-12:
            return 0.0
        return math.copysign(math.inf, gap) if variance <= 0 else gap / math.sqrt(variance)

    def solve(target, low, high):
        for _ in range(BISECTIONS):
            middle = (low + high) / 2
            low, high = (middle, high) if statistic(middle) > target else (low, middle)
        return (low + high) / 2

    estimate = (first_only - second_only) / total
    return solve(Z_95, -1 + 1e-12, estimate), solve(-Z_95, estimate, 1 - 1e-12)


def verdict(interval, best_lower_limit, is_more_specific):
    """The decision rule fixed before scoring. `best_lower_limit` is the lower limit had Jev missed no RCT."""
    if best_lower_limit <= -MARGIN:
        return "inconclusive"
    return "at least as good" if interval[0] > -MARGIN and is_more_specific else "criterion not met"
