"""Purpose: Recalculate Tables S5, S8 to S12, S16 and S17 of the paper, and the ROC points of Figures S1 and S3.
Inputs:  reference_local.csv, made by reconstruct_reference.py.
Outputs: ../results/{table_s5,table_s8,table_s9,table_s10,table_s11,table_s12,table_s16,table_s17,roc_points}.csv.
Depends: Python 3.12 standard library. No model is called.

The main analysis counts every record once. Table S10 uses the sampling weights.
Table S11 is Table S17 with the clinician's first review only.
Table S12 gives the cutoff from the development rule, for both sets of labels.

Example: python reproduce_results.py reference_local.csv
"""
import sys

from benchmark import (
    ACCURACY_HEADER,
    DATA,
    DATASET_GROUPS,
    VALIDATION,
    accuracy_with_intervals,
    counted,
    keeps_by_filter,
    keeps_by_score,
    matched_cutoff,
    mean_rates,
    percent,
    pooled_rates,
    read_csv,
    weighted_rates,
    write_csv,
)

RECOMMENDED, DEVELOPMENT_RULE = 12, 2
BALANCED, HIGH = keeps_by_filter("balanced"), keeps_by_filter("high_sensitivity")
GROUP_WITH_HIGH = "Three unconditioned"
WITHOUT_HEDGES = {
    "All except Clinical Hedges": tuple(c for c in DATASET_GROUPS["Five"] if c != "Clinical Hedges"),
    "Unconditioned, except Clinical Hedges": tuple(c for c in DATASET_GROUPS[GROUP_WITH_HIGH] if c != "Clinical Hedges"),
}
WITHOUT_ABSTRACT = {r["pmid"] for r in read_csv(DATA / "records_without_abstract.csv")}


def retained_without_abstract(row):
    """Score at or above 0.12, or no abstract: the optional, more cautious setting."""
    return row["pmid"] in WITHOUT_ABSTRACT or keeps_by_score("1.16", RECOMMENDED)(row)


def development_rule():
    """The cutoff given by the rule that was fixed before scoring."""
    return "Jev (development rule)", f"{DEVELOPMENT_RULE / 100:.2f}", keeps_by_score("1.16", DEVELOPMENT_RULE)


def methods_of_table_s17(rows, group, estimate):
    cohorts = DATASET_GROUPS[group]
    yield "Cochrane balanced", "", BALANCED
    if group == GROUP_WITH_HIGH:
        yield "Cochrane high-sensitivity filter", "", HIGH
    yield "Jev, title alone if no abstract (recommended)", "0.12", keeps_by_score("1.16", RECOMMENDED)
    yield "Jev, always retained if no abstract (optional)", "0.12", retained_without_abstract
    cutoffs = [("Jev (matched to balanced)", matched_cutoff(rows, cohorts, BALANCED, estimate))]
    if group == GROUP_WITH_HIGH:
        cutoffs.append(("Jev (matched to high-sensitivity filter)", matched_cutoff(rows, cohorts, HIGH, estimate)))
    for name, cutoff in cutoffs:
        yield name, f"{cutoff / 100:.2f}", keeps_by_score("1.16", cutoff)


def table_s17(rows):
    for group, cohorts in DATASET_GROUPS.items():
        for name, cutoff, keeps in methods_of_table_s17(rows, group, pooled_rates):
            yield [group, name, cutoff, *accuracy_with_intervals(rows, cohorts, keeps)]


def table_s5(rows):
    for group, cohorts in DATASET_GROUPS.items():
        references = [("Human-confirmed, pooled", pooled_rates, {}),
                      ("Human-confirmed, equal-dataset", mean_rates, {}),
                      ("Human-confirmed, weighted", weighted_rates, {}),
                      ("Original, pooled", pooled_rates, {"label": "original_rct"}),
                      ("Original, equal-dataset", mean_rates, {"label": "original_rct"})]
        methods = [("Jev 0.12", keeps_by_score("1.16", RECOMMENDED)), ("Jev 0.02", keeps_by_score("1.16", DEVELOPMENT_RULE)), ("Balanced filter", BALANCED)]
        methods += [("High-sensitivity filter", HIGH)] if group == GROUP_WITH_HIGH else []
        for reference, estimate, options in references:
            for name, keeps in methods:
                yield [group, reference, name, *map(percent, estimate(rows, cohorts, keeps, **options))]


def cutoff_with_no_more_misses(rows):
    """Highest cutoff for 1.16.0 that misses no more RCT reports than 1.14.0 at 0.12 in the five datasets."""
    limit = counted(rows, DATASET_GROUPS["Five"], keeps_by_score("1.14", RECOMMENDED))[1]
    return max(c for c in range(101) if counted(rows, DATASET_GROUPS["Five"], keeps_by_score("1.16", c))[1] <= limit)


def table_s8(rows):
    for group in ("Five", "Three external"):
        for version, cutoff in (("1.14", RECOMMENDED), ("1.16", RECOMMENDED), ("1.16", cutoff_with_no_more_misses(rows))):
            keeps = keeps_by_score(version, cutoff)
            retained, missed = counted(rows, DATASET_GROUPS[group], keeps)
            yield [group, f"{version}.0", f"{cutoff / 100:.2f}", *map(percent, pooled_rates(rows, DATASET_GROUPS[group], keeps)), missed, retained]


def table_s9(rows):
    with_abstract = [r for r in rows if r["pmid"] not in WITHOUT_ABSTRACT]
    scored = keeps_by_score("1.16", RECOMMENDED)
    for group, cohorts in DATASET_GROUPS.items():
        filters = [("Balanced filter", BALANCED)] + ([("High-sensitivity filter", HIGH)] if group == GROUP_WITH_HIGH else [])
        methods = [(name, rows, keeps) for name, keeps in filters]
        methods += [("Jev 0.12, title alone if no abstract (recommended)", rows, scored), ("Jev 0.12, always retained if no abstract (optional)", rows, retained_without_abstract)]
        methods += [(f"{name}, records with an abstract", with_abstract, keeps) for name, keeps in [*filters, ("Jev 0.12", scored)]]
        for name, part, keeps in methods:
            retained, missed = counted(part, cohorts, keeps)
            yield [group, name, sum(r["cohort"] in cohorts for r in part), *map(percent, pooled_rates(part, cohorts, keeps)), retained, missed]


def table_s10(rows):
    for group, cohorts in DATASET_GROUPS.items():
        methods = list(methods_of_table_s17(rows, group, weighted_rates))
        first_matched = next(i for i, (name, *_) in enumerate(methods) if "matched" in name)
        methods.insert(first_matched, development_rule())
        for name, cutoff, keeps in methods:
            yield [group, name, cutoff, *map(percent, weighted_rates(rows, cohorts, keeps)), counted(rows, cohorts, keeps)[0]]


def table_s16(rows):
    """The five datasets without Clinical Hedges."""
    for group, cohorts in WITHOUT_HEDGES.items():
        methods = [("Cochrane balanced", BALANCED)] + ([("Cochrane high-sensitivity filter", HIGH)] if group != "All except Clinical Hedges" else [])
        for name, keeps in [*methods, ("Jev 0.12", keeps_by_score("1.16", RECOMMENDED))]:
            yield [group, name, *accuracy_with_intervals(rows, cohorts, keeps)]


def with_first_review_labels(rows):
    return [{**r, "corrected_rct": r["first_review_rct"]} for r in rows]


def table_s11(rows):
    """Table S17 without the second look at the 18 proposals that the clinician had first declined."""
    return table_s17(with_first_review_labels(rows))


def table_s12(rows):
    _, cutoff, keeps = development_rule()
    for group, cohorts in DATASET_GROUPS.items():
        for labels, labelled in (("Final", rows), ("First review only", with_first_review_labels(rows))):
            yield [group, labels, cutoff, *accuracy_with_intervals(labelled, cohorts, keeps)]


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
    accuracy = ["sensitivity_percent", "specificity_percent"]
    for name, table in (("table_s17.csv", table_s17), ("table_s11.csv", table_s11)):
        write_csv(name, ["datasets", "method", "cutoff", *ACCURACY_HEADER], table(rows))
    write_csv("table_s16.csv", ["datasets", "method", *ACCURACY_HEADER], table_s16(rows))
    write_csv("table_s12.csv", ["datasets", "labels", "cutoff", *ACCURACY_HEADER], table_s12(rows))
    write_csv("table_s5.csv", ["datasets", "reference", "method", *accuracy], table_s5(rows))
    write_csv("table_s8.csv", ["datasets", "version", "cutoff", *accuracy, "rct_reports_missed", "retained"], table_s8(rows))
    write_csv("table_s9.csv", ["datasets", "method", "records", *accuracy, "retained", "rct_reports_missed"], table_s9(rows))
    write_csv("table_s10.csv", ["datasets", "method", "cutoff", *accuracy, "retained"], table_s10(rows))
    write_csv("roc_points.csv", ["set", "method", "cutoff", "sensitivity", "specificity"], roc_points(rows))
    print((VALIDATION / "results" / "table_s17.csv").read_text())


if __name__ == "__main__":
    main()
