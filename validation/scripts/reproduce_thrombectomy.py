"""Purpose: Recalculate the results of supplement section S5 (the thrombectomy dataset on its own).
Inputs:  1 = the thrombectomy dataset, your own download (zip file or Final_evaluation.xlsx);
         ../data/{scores,thrombectomy_rows,label_changes}.csv.
Outputs: ../results/{thrombectomy_planned,thrombectomy_without_protocols}.csv. Counts and rates only.
Depends: Python 3.12, openpyxl. No model is called.

thrombectomy_planned.csv is the planned analysis with the labels as distributed; only its main analysis of
2,230 records is recalculated. thrombectomy_without_protocols.csv is post hoc.

Example: python reproduce_thrombectomy.py thrombectomy.zip
"""
import sys

from benchmark import (
    VALIDATION,
    keeps_by_filter,
    keeps_by_score,
    percent,
    wilson_interval,
    write_csv,
)
from paired import tango_interval, verdict
from thrombectomy import NOT_ONE_TRIAL, thrombectomy_rows

JEV = ("Jev 0.12", keeps_by_score("1.16", 12))
CLASSIFIER = ("Cochrane RCT Classifier", keeps_by_filter("classifier"))
FILTERS = [("Cochrane balanced", keeps_by_filter("balanced")), ("Cochrane high-sensitivity", keeps_by_filter("high_sensitivity"))]
HEADER = ["records_analyzed", "method", "rct_kept", "rct_missed", "other_kept", "other_removed",
          "sensitivity_percent", "sensitivity_percent_ci_low", "sensitivity_percent_ci_high",
          "specificity_percent", "specificity_percent_ci_low", "specificity_percent_ci_high", "retained",
          "difference_points", "difference_ci_low", "difference_ci_high", "verdict"]


def split_by_label(rows):
    return ([r for r in rows if r["distributed_rct"] == wanted] for wanted in ("1", "0"))


def accuracy(rows, keeps):
    trials, others = split_by_label(rows)
    rct_kept, other_kept = sum(map(keeps, trials)), sum(map(keeps, others))
    sensitivity, specificity = rct_kept / len(trials), 1 - other_kept / len(others)
    cells = [rct_kept, len(trials) - rct_kept, other_kept, len(others) - other_kept]
    cells += [percent(v) for v in (sensitivity, *wilson_interval(sensitivity, len(trials)))]
    cells += [percent(v) for v in (specificity, *wilson_interval(specificity, len(others)))]
    return [*cells, rct_kept + other_kept], specificity


def comparison(rows, keeps, is_more_specific):
    """Jev minus the method, among the records labeled as RCTs."""
    trials, _ = split_by_label(rows)
    jev = JEV[1]
    jev_only = sum(jev(r) and not keeps(r) for r in trials)
    method_only = sum(keeps(r) and not jev(r) for r in trials)
    interval = tango_interval(jev_only, method_only, len(trials))
    missed = sum(not keeps(r) for r in trials)
    best_lower_limit = tango_interval(missed, 0, len(trials))[0]
    difference = (jev_only - method_only) / len(trials)
    return [*(percent(v) for v in (difference, *interval)), verdict(interval, best_lower_limit, is_more_specific)]


def block(label, rows, methods):
    jev_cells, jev_specificity = accuracy(rows, JEV[1])
    yield [label, JEV[0], *jev_cells, "", "", "", ""]
    for name, keeps in methods:
        cells, specificity = accuracy(rows, keeps)
        *difference, decision = comparison(rows, keeps, jev_specificity > specificity)
        # The decision rule fixed before scoring applies to the two filters. The comparison with the classifier was secondary.
        yield [label, name, *cells, *difference, "" if name == CLASSIFIER[0] else decision]


def planned(main):
    yield from block("Main analysis", main, [*FILTERS, CLASSIFIER])


def without_protocols(main):
    methods = [*FILTERS, CLASSIFIER]
    left_out = {
        "Without the 26 RCT-labeled records with protocol wording in the title": lambda r: r["distributed_rct"] == "1" and r["has_protocol_title"],
        "Without all 27 protocols": lambda r: r["distributed_rct"] != r["corrected_rct"] and r["pmid"] not in NOT_ONE_TRIAL,
        "Without all 29 records relabeled as non-RCT": lambda r: r["distributed_rct"] != r["corrected_rct"],
    }
    for label, is_left_out in left_out.items():
        yield from block(label, [r for r in main if not is_left_out(r)], methods)


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main_rows = thrombectomy_rows(sys.argv[1])
    for name, table in (("thrombectomy_planned.csv", planned(main_rows)), ("thrombectomy_without_protocols.csv", without_protocols(main_rows))):
        write_csv(name, HEADER, table)
        print((VALIDATION / "results" / name).read_text())


if __name__ == "__main__":
    main()
