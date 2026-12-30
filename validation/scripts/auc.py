"""Purpose: Area under the ROC curve of the Jev 1.16.0 score, with the 95% confidence interval of DeLong.
Inputs:  rows with a score and a label.
Outputs: functions only.
Depends: Python 3.12 standard library."""
import math
from bisect import bisect_left, bisect_right

from benchmark import SCORE_COLUMN, Z_95


def placements(values, others):
    """For each value, the share of `others` below it. Ties count half."""
    ordered = sorted(others)
    return [(bisect_left(ordered, value) + bisect_right(ordered, value)) / 2 / len(ordered) for value in values]


def sample_variance(values):
    mean = sum(values) / len(values)
    return sum((value - mean) ** 2 for value in values) / (len(values) - 1)


def area_with_interval(rows, label="corrected_rct"):
    """Records, RCT reports, AUC and its interval."""
    trials, others = ([float(r[SCORE_COLUMN["1.16"]]) for r in rows if r[label] == wanted] for wanted in ("1", "0"))
    by_trial = placements(trials, others)
    by_other = [1 - share for share in placements(others, trials)]
    area = sum(by_trial) / len(by_trial)
    error = math.sqrt(sample_variance(by_trial) / len(trials) + sample_variance(by_other) / len(others))
    return len(rows), len(trials), area, area - Z_95 * error, area + Z_95 * error
