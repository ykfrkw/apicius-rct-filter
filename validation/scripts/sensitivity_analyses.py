"""Purpose: Build the sensitivity analyses of the five datasets (Table S4 of the paper), in one long table.
Inputs:  rows of reference_local.csv; ../data/scores.csv.
Outputs: rows only; reproduce_results.py writes ../results/sensitivity_analyses.csv.
Depends: Python 3.12 standard library.

A cell is empty where the analysis does not report that number.
"""
from benchmark import (
    ACCURACY_HEADER,
    DATASET_GROUPS,
    accuracy_with_intervals,
    counted,
    keeps_by_filter,
    keeps_by_score,
    matched_cutoff,
    mean_rates,
    percent,
    pooled_rates,
    read_scores,
    weighted_rates,
)

RECOMMENDED, DEVELOPMENT_RULE = 12, 2
BALANCED, HIGH = keeps_by_filter("balanced"), keeps_by_filter("high_sensitivity")
GROUP_WITH_HIGH = "Three unconditioned"
HEADER = ["datasets", "analysis", "method", "cutoff", *ACCURACY_HEADER]
WITHOUT_HEDGES = {
    "All except Clinical Hedges": tuple(c for c in DATASET_GROUPS["Five"] if c != "Clinical Hedges"),
    "Unconditioned, except Clinical Hedges": tuple(c for c in DATASET_GROUPS[GROUP_WITH_HIGH] if c != "Clinical Hedges"),
}
CREAT_POOLED = {"Two CREAT": ("CREAT random", "CREAT cancer")}
WITHOUT_ABSTRACT = {r["pmid"] for r in read_scores() if r["has_abstract"] == "0"}


def cells(datasets, analysis, method, cutoff="", **numbers):
    return [datasets, analysis, method, cutoff, *(numbers.get(column, "") for column in ACCURACY_HEADER)]


def full_cells(rows, datasets, cohorts, analysis, method, cutoff, keeps):
    return [datasets, analysis, method, cutoff, *accuracy_with_intervals(rows, cohorts, keeps)]


def rate_cells(rates):
    return dict(zip(("sensitivity_percent", "specificity_percent"), map(percent, rates), strict=True))


def as_cutoff(hundredths):
    return f"{hundredths / 100:.2f}"


def retained_without_abstract(row):
    """Score at or above 0.12, or no abstract: the optional, more cautious setting."""
    return row["pmid"] in WITHOUT_ABSTRACT or keeps_by_score("1.16", RECOMMENDED)(row)


def development_rule():
    """The cutoff given by the rule that was fixed before scoring."""
    return "Jev (development rule)", as_cutoff(DEVELOPMENT_RULE), keeps_by_score("1.16", DEVELOPMENT_RULE)


def methods_of_five_datasets(rows, group, estimate):
    cohorts = DATASET_GROUPS[group]
    yield "Cochrane balanced", "", BALANCED
    if group == GROUP_WITH_HIGH:
        yield "Cochrane high-sensitivity filter", "", HIGH
    yield "Jev, title alone if no abstract (recommended)", as_cutoff(RECOMMENDED), keeps_by_score("1.16", RECOMMENDED)
    yield "Jev, always retained if no abstract (optional)", as_cutoff(RECOMMENDED), retained_without_abstract
    cutoffs = [("Jev (matched to balanced)", matched_cutoff(rows, cohorts, BALANCED, estimate))]
    if group == GROUP_WITH_HIGH:
        cutoffs.append(("Jev (matched to high-sensitivity filter)", matched_cutoff(rows, cohorts, HIGH, estimate)))
    for name, cutoff in cutoffs:
        yield name, as_cutoff(cutoff), keeps_by_score("1.16", cutoff)


def five_datasets(rows):
    """Every record counts once: the rows of five_datasets.csv."""
    for group, cohorts in DATASET_GROUPS.items():
        for name, cutoff, keeps in methods_of_five_datasets(rows, group, pooled_rates):
            yield [group, name, cutoff, *accuracy_with_intervals(rows, cohorts, keeps)]


def references_and_averaging(rows):
    for group, cohorts in DATASET_GROUPS.items():
        references = [("Human-confirmed, pooled", pooled_rates, {}),
                      ("Human-confirmed, equal-dataset", mean_rates, {}),
                      ("Human-confirmed, weighted", weighted_rates, {}),
                      ("Original, pooled", pooled_rates, {"label": "original_rct"}),
                      ("Original, equal-dataset", mean_rates, {"label": "original_rct"})]
        methods = [("Jev 0.12", as_cutoff(RECOMMENDED), keeps_by_score("1.16", RECOMMENDED)),
                   ("Jev 0.02", as_cutoff(DEVELOPMENT_RULE), keeps_by_score("1.16", DEVELOPMENT_RULE)),
                   ("Balanced filter", "", BALANCED)]
        methods += [("High-sensitivity filter", "", HIGH)] if group == GROUP_WITH_HIGH else []
        for reference, estimate, options in references:
            for name, cutoff, keeps in methods:
                rates = rate_cells(estimate(rows, cohorts, keeps, **options))
                yield cells(group, f"Reference labels and averaging: {reference}", name, cutoff, **rates)


def records_without_abstract(rows):
    with_abstract = [r for r in rows if r["pmid"] not in WITHOUT_ABSTRACT]
    scored, cutoff_scored = keeps_by_score("1.16", RECOMMENDED), as_cutoff(RECOMMENDED)
    for group, cohorts in DATASET_GROUPS.items():
        filters = [("Balanced filter", "", BALANCED)] + ([("High-sensitivity filter", "", HIGH)] if group == GROUP_WITH_HIGH else [])
        methods = [(name, cutoff, rows, keeps) for name, cutoff, keeps in filters]
        methods += [("Jev 0.12, title alone if no abstract (recommended)", cutoff_scored, rows, scored),
                    ("Jev 0.12, always retained if no abstract (optional)", cutoff_scored, rows, retained_without_abstract)]
        methods += [(f"{name}, records with an abstract", cutoff, with_abstract, keeps)
                    for name, cutoff, keeps in [*filters, ("Jev 0.12", cutoff_scored, scored)]]
        for name, cutoff, part, keeps in methods:
            retained, missed = counted(part, cohorts, keeps)
            yield cells(group, "Records without an abstract", name, cutoff, **rate_cells(pooled_rates(part, cohorts, keeps)),
                        records=sum(r["cohort"] in cohorts for r in part), retained=retained, rct_reports_missed=missed)


def weighted(rows):
    for group, cohorts in DATASET_GROUPS.items():
        methods = list(methods_of_five_datasets(rows, group, weighted_rates))
        first_matched = next(i for i, (name, *_) in enumerate(methods) if "matched" in name)
        methods.insert(first_matched, development_rule())
        for name, cutoff, keeps in methods:
            yield cells(group, "Weighted by sampling weights", name, cutoff,
                        **rate_cells(weighted_rates(rows, cohorts, keeps)), retained=counted(rows, cohorts, keeps)[0])


def with_first_review_labels(rows):
    return [{**r, "corrected_rct": r["first_review_rct"]} for r in rows]


def first_review_only(rows):
    """five_datasets.csv without the second look at the 18 proposals that the clinician had first declined."""
    for group, *others in five_datasets(with_first_review_labels(rows)):
        yield [group, "First review only", *others]


def development_rule_cutoff(rows):
    _, cutoff, keeps = development_rule()
    for group, cohorts in DATASET_GROUPS.items():
        for labels, labeled_rows in (("final labels", rows), ("first review only", with_first_review_labels(rows))):
            yield full_cells(labeled_rows, group, cohorts, f"Development-rule cutoff, {labels}", "Jev", cutoff, keeps)


def without_clinical_hedges(rows):
    for group, cohorts in WITHOUT_HEDGES.items():
        methods = [("Cochrane balanced", "", BALANCED)]
        methods += [("Cochrane high-sensitivity filter", "", HIGH)] if group != "All except Clinical Hedges" else []
        methods.append(("Jev 0.12", as_cutoff(RECOMMENDED), keeps_by_score("1.16", RECOMMENDED)))
        for name, cutoff, keeps in methods:
            yield full_cells(rows, group, cohorts, "Without Clinical Hedges", name, cutoff, keeps)


def filter_then_jev_and_creat(rows):
    """The high-sensitivity filter followed by Jev, and the two CREAT datasets pooled."""
    jev, cutoff = keeps_by_score("1.16", RECOMMENDED), as_cutoff(RECOMMENDED)
    original = [{**r, "corrected_rct": r["original_rct"]} for r in rows]
    for labels, labeled_rows in (("corrected labels", rows), ("original labels", original)):
        yield full_cells(labeled_rows, GROUP_WITH_HIGH, DATASET_GROUPS[GROUP_WITH_HIGH], f"Filter followed by Jev, {labels}",
                         "High-sensitivity filter followed by Jev 0.12", cutoff, lambda row: HIGH(row) and jev(row))
        for group, cohorts in CREAT_POOLED.items():
            for name, shown, keeps in (("Cochrane balanced", "", BALANCED), ("Jev 0.12", cutoff, jev)):
                yield full_cells(labeled_rows, group, cohorts, f"CREAT datasets pooled, {labels}", name, shown, keeps)


def sensitivity_analyses(rows):
    for analysis in (references_and_averaging, records_without_abstract, weighted, first_review_only,
                     development_rule_cutoff, without_clinical_hedges, filter_then_jev_and_creat):
        yield from analysis(rows)
