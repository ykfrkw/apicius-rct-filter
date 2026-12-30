"""Purpose: Shared names and calculations for the benchmark scripts.
Inputs:  ../data/scores.csv; rows of reference_local.csv, made by reconstruct_reference.py.
Outputs: functions only.
Depends: Python 3.12 standard library."""
import csv
import math
from pathlib import Path

VALIDATION = Path(__file__).resolve().parent.parent
DATA = VALIDATION / "data"
FIVE = ("StudyTypeTeller", "Clinical Hedges", "Seven journals", "CREAT random", "CREAT cancer")
Z_95 = 1.959963984540054
THROMBECTOMY = "Thrombectomy"
DATASET_GROUPS = {"Five": FIVE, "Three unconditioned": FIVE[:3], "Three external": FIVE[2:]}
SCORE_COLUMN = {"1.16": "jev_1_16_0_score", "1.14": "jev_1_14_0_score"}
ACCURACY_HEADER = [f"{name}{end}" for name in ("sensitivity_percent", "specificity_percent") for end in ("", "_ci_low", "_ci_high")]
ACCURACY_HEADER += ["rct_reports_missed", "rct_reports", "retained", "records"]


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def read_scores(dataset=None):
    """The rows of scores.csv, for one dataset or for all of them."""
    rows = read_csv(DATA / "scores.csv")
    return rows if dataset is None else [r for r in rows if r["dataset"] == dataset]


def write_csv(name, header, rows):
    with (VALIDATION / "results" / name).open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target, lineterminator="\n")
        writer.writerows([header, *rows])


def percent(value):
    return f"{100 * value:.2f}"


def keeps_by_score(version, cutoff_hundredths):
    column = SCORE_COLUMN[version]
    return lambda row: round(float(row[column]) * 100, 6) >= cutoff_hundredths


def keeps_by_filter(name):
    return lambda row: row[name] == "1"


def rates(rows, keeps, label="corrected_rct", is_weighted=False):
    """Sensitivity and specificity in one set of records."""
    kept = {"1": 0.0, "0": 0.0}
    total = {"1": 0.0, "0": 0.0}
    for row in rows:
        if is_weighted and not row["cohort_weight"]:
            continue
        weight = float(row["cohort_weight"]) if is_weighted else 1.0
        total[row[label]] += weight
        kept[row[label]] += weight * keeps(row)
    return kept["1"] / total["1"], 1 - kept["0"] / total["0"]


def pooled_rates(rows, cohorts, keeps, **options):
    """Every record counts once, as in the main analysis."""
    return rates([r for r in rows if r["cohort"] in cohorts], keeps, **options)


def mean_rates(rows, cohorts, keeps, **options):
    """Equal weight for every dataset."""
    pairs = [rates([r for r in rows if r["cohort"] == cohort], keeps, **options) for cohort in cohorts]
    return tuple(sum(pair[i] for pair in pairs) / len(pairs) for i in (0, 1))


def weighted_rates(rows, cohorts, keeps):
    """Sampling weights and equal weight for every dataset, as in the supplementary analysis."""
    return mean_rates(rows, cohorts, keeps, is_weighted=True)


def matched_cutoff(rows, cohorts, comparator, estimate=pooled_rates, version="1.16"):
    """Highest cutoff, in hundredths, at least as sensitive as the comparator filter."""
    target = estimate(rows, cohorts, comparator)[0]
    return max(c for c in range(101) if estimate(rows, cohorts, keeps_by_score(version, c))[0] >= target - 1e-10)


def wilson_interval(proportion, total):
    """95% confidence interval of a proportion observed in `total` records."""
    centre = proportion + Z_95**2 / (2 * total)
    half = Z_95 * math.sqrt(proportion * (1 - proportion) / total + Z_95**2 / (4 * total**2))
    scale = 1 + Z_95**2 / total
    return max(0.0, centre - half) / scale, min(scale, centre + half) / scale


def counted(rows, cohorts, keeps):
    """Records retained, and RCT reports missed, in the full datasets."""
    part = [r for r in rows if r["cohort"] in cohorts]
    return sum(map(keeps, part)), sum(r["corrected_rct"] == "1" and not keeps(r) for r in part)


def accuracy_with_intervals(rows, cohorts, keeps):
    """The cells of ACCURACY_HEADER for one method."""
    part = [r for r in rows if r["cohort"] in cohorts]
    trials = sum(r["corrected_rct"] == "1" for r in part)
    sensitivity, specificity = pooled_rates(rows, cohorts, keeps)
    intervals = [*wilson_interval(sensitivity, trials), *wilson_interval(specificity, len(part) - trials)]
    low, high, low_specificity, high_specificity = map(percent, intervals)
    retained, missed = counted(rows, cohorts, keeps)
    return [percent(sensitivity), low, high, percent(specificity), low_specificity, high_specificity, missed, trials, retained, len(part)]
