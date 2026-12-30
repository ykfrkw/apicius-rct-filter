"""Purpose: Recalculate Table S4 (datasets without thrombectomy) and the version comparison of the paper, and results not in the paper.
Inputs:  reference_local.csv, made by reconstruct_reference.py; ../data/scores.csv.
Outputs: ../results/{original_labels_by_dataset,sensitivity_analyses,versions,five_datasets,roc_points}.csv.
Depends: Python 3.12 standard library. No model is called.

The main analysis counts every record once.

Example: python reproduce_results.py reference_local.csv
"""
import sys

from benchmark import (
    ACCURACY_HEADER,
    DATASET_GROUPS,
    FIVE,
    VALIDATION,
    accuracy_with_intervals,
    counted,
    keeps_by_score,
    percent,
    pooled_rates,
    read_csv,
    write_csv,
)
from sensitivity_analyses import (
    BALANCED,
    DEVELOPMENT_RULE,
    GROUP_WITH_HIGH,
    HEADER,
    HIGH,
    RECOMMENDED,
    five_datasets,
    sensitivity_analyses,
)


def original_labels_by_dataset(rows):
    """Each of the five datasets with its original labels."""
    for cohort in FIVE:
        methods = [("Jev", f"{c / 100:.2f}", keeps_by_score("1.16", c)) for c in (RECOMMENDED, DEVELOPMENT_RULE)]
        methods.append(("Cochrane balanced", "", BALANCED))
        # The high-sensitivity filter cannot be evaluated in the CREAT datasets.
        if not cohort.startswith("CREAT"):
            methods.append(("Cochrane high-sensitivity filter", "", HIGH))
        original = [{**r, "corrected_rct": r["original_rct"]} for r in rows if r["cohort"] == cohort]
        for name, cutoff, keeps in methods:
            yield [cohort, name, cutoff, *accuracy_with_intervals(original, (cohort,), keeps)]


def cutoff_with_no_more_misses(rows):
    """Highest cutoff for 1.16.0 that misses no more RCT reports than 1.14.0 at 0.12 in the five datasets."""
    limit = counted(rows, DATASET_GROUPS["Five"], keeps_by_score("1.14", RECOMMENDED))[1]
    return max(c for c in range(101) if counted(rows, DATASET_GROUPS["Five"], keeps_by_score("1.16", c))[1] <= limit)


def versions(rows):
    for group in ("Five", "Three external"):
        for version, cutoff in (("1.14", RECOMMENDED), ("1.16", RECOMMENDED), ("1.16", cutoff_with_no_more_misses(rows))):
            keeps = keeps_by_score(version, cutoff)
            retained, missed = counted(rows, DATASET_GROUPS[group], keeps)
            yield [group, f"{version}.0", f"{cutoff / 100:.2f}", *map(percent, pooled_rates(rows, DATASET_GROUPS[group], keeps)), missed, retained]


def roc_points(rows):
    for group, cohorts in DATASET_GROUPS.items():
        for version in ("1.16", "1.14"):
            for cutoff in range(101):
                yield [group, f"Jev {version}", cutoff / 100, *pooled_rates(rows, cohorts, keeps_by_score(version, cutoff))]
        yield [group, "balanced", "", *pooled_rates(rows, cohorts, BALANCED)]
        if group == GROUP_WITH_HIGH:
            yield [group, "high-sensitivity", "", *pooled_rates(rows, cohorts, HIGH)]


def main():
    rows = read_csv(sys.argv[1])
    write_csv("five_datasets.csv", ["datasets", "method", "cutoff", *ACCURACY_HEADER], five_datasets(rows))
    write_csv("original_labels_by_dataset.csv", ["dataset", "method", "cutoff", *ACCURACY_HEADER], original_labels_by_dataset(rows))
    write_csv("sensitivity_analyses.csv", HEADER, sensitivity_analyses(rows))
    header = ["datasets", "version", "cutoff", "sensitivity_percent", "specificity_percent", "rct_reports_missed", "retained"]
    write_csv("versions.csv", header, versions(rows))
    write_csv("roc_points.csv", ["set", "method", "cutoff", "sensitivity", "specificity"], roc_points(rows))
    print((VALIDATION / "results" / "five_datasets.csv").read_text())


if __name__ == "__main__":
    main()
