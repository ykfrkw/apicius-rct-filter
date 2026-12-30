"""Purpose: Recalculate Tables 1, 2, S3 and S4 (pooled datasets), Figures 1 and 2 and the AUCs of the paper.
Inputs:  1 = reference_local.csv, made by reconstruct_reference.py; 2 = the thrombectomy dataset, your own download
         (zip file or Final_evaluation.xlsx); ../data/{scores,thrombectomy_rows,label_changes}.csv.
Outputs: ../results/{six_datasets,external_datasets,pooled_sensitivity_analyses,auc,by_dataset,
         six_datasets_labels_as_distributed}.csv and
         ../figures/{figure1,figure2,figureS4}.png. Pooled counts and rates only.
Depends: Python 3.12, openpyxl, matplotlib. No model is called.

Example: python reproduce_six_datasets.py reference_local.csv thrombectomy.zip
"""
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from auc import area_with_interval
from benchmark import (
    ACCURACY_HEADER,
    FIVE,
    THROMBECTOMY,
    VALIDATION,
    accuracy_with_intervals,
    keeps_by_filter,
    keeps_by_score,
    matched_cutoff,
    pooled_rates,
    read_csv,
    read_scores,
    write_csv,
)
from thrombectomy import thrombectomy_rows

GROUPS = {"Six": (*FIVE, THROMBECTOMY), "Four": (*FIVE[:3], THROMBECTOMY)}
# Without the two datasets used to develop the question.
EXTERNAL_GROUPS = {"Four external": (*FIVE[2:], THROMBECTOMY), "Two external": (FIVE[2], THROMBECTOMY)}
AUC_GROUPS = {**GROUPS, **EXTERNAL_GROUPS, "Two development": FIVE[:2]}
RECOMMENDED = 12
CAUTIOUS = 2
METHODS = {
    "tag": ("PubMed RCT tag", keeps_by_filter("rct_tag")),
    "balanced": ("Cochrane balanced", keeps_by_filter("balanced")),
    "high": ("Cochrane high-sensitivity filter", keeps_by_filter("high_sensitivity")),
    "jev": ("Jev (recommended)", keeps_by_score("1.16", RECOMMENDED)),
}
MATCHED = {"balanced": "Jev (matched to balanced)", "high": "Jev (matched to high-sensitivity filter)"}
INK, MUTED, GRID, BLUE, GREEN = "#1f1f1d", "#66655f", "#e4e3de", "#257de0", "#1b8a5a"
MARKERS = {
    "balanced": ("s", INK, "Cochrane balanced filter"),
    "high": ("^", MUTED, "Cochrane high-sensitivity filter"),
    "tag": ("D", GREEN, "PubMed RCT tag"),
}
# The axis starts at 80% because the PubMed tag has a sensitivity of 84% in the six datasets.
LOWEST_SENSITIVITY = 80
PANELS = {"Six": ("A  Six datasets", 25), "Four": ("B  Four datasets, without CREAT", 45)}
EXTERNAL_PANELS = {"Four external": ("A  Four external datasets", 25), "Two external": ("B  Two external datasets, without CREAT", 45)}


def comparators(cohorts):
    """The high-sensitivity filter cannot be evaluated in the CREAT datasets."""
    return ["balanced"] if any(c.startswith("CREAT") for c in cohorts) else ["balanced", "high"]


def table(rows, groups):
    for group, cohorts in groups.items():
        for key in ("tag", *comparators(cohorts), "jev"):
            name, keeps = METHODS[key]
            yield [group, name, "0.12" if key == "jev" else "", *accuracy_with_intervals(rows, cohorts, keeps)]
        for key in comparators(cohorts):
            cutoff = matched_cutoff(rows, cohorts, METHODS[key][1])
            yield [group, MATCHED[key], f"{cutoff / 100:.2f}", *accuracy_with_intervals(rows, cohorts, keeps_by_score("1.16", cutoff))]


def with_original_labels(rows):
    return [{**r, "corrected_rct": r["distributed_rct" if r["cohort"] == THROMBECTOMY else "original_rct"]} for r in rows]


def areas(rows):
    """AUC with corrected labels, with thrombectomy as distributed, and with every original label."""
    labelings = {
        "corrected": rows,
        "thrombectomy as distributed": [{**r, "corrected_rct": r["distributed_rct"]} if r["cohort"] == THROMBECTOMY else r for r in rows],
        "original": with_original_labels(rows),
    }
    for labels, labeled_rows in labelings.items():
        for group, cohorts in AUC_GROUPS.items():
            # A grouping without thrombectomy does not change when only its labels do.
            if labels == "thrombectomy as distributed" and THROMBECTOMY not in cohorts:
                continue
            records, trials, *area = area_with_interval([r for r in labeled_rows if r["cohort"] in cohorts])
            yield [group, labels, records, trials, *(f"{value:.5f}" for value in area)]


def pooled_sensitivity(rows, has_abstract):
    """Other labels, a cutoff of 0.02, records without an abstract, and Jev after the high-sensitivity filter."""
    original = with_original_labels(rows)
    distributed = [o if o["cohort"] == THROMBECTOMY else r for r, o in zip(rows, original, strict=True)]
    recommended, high = METHODS["jev"][1], METHODS["high"][1]
    for group, cohorts in {**GROUPS, "Four external": EXTERNAL_GROUPS["Four external"]}.items():
        settings = [("Jev 0.12", recommended), ("Jev 0.02", keeps_by_score("1.16", CAUTIOUS))]
        settings += [(METHODS[key][0], METHODS[key][1]) for key in comparators(cohorts)]
        always = ("Jev 0.12, no abstract: always retained", lambda r: not has_abstract[r["cohort"], r["pmid"]] or recommended(r))
        after_filter = [("High-sensitivity filter, then Jev 0.12", lambda r: high(r) and recommended(r))] if "high" in comparators(cohorts) else []
        for labels, labeled_rows, methods in (
            ("corrected", rows, [*settings, always, *after_filter]),
            ("original", original, settings),
            ("original in thrombectomy only", distributed, settings),
        ):
            for name, keeps in methods:
                yield [group, labels, name, *accuracy_with_intervals(labeled_rows, cohorts, keeps)]


def by_dataset(relabeled, indexed):
    """Each dataset on its own, with corrected and original labels."""
    labelings = (("corrected", relabeled), ("original", with_original_labels(relabeled)))
    for cohort, (labels, rows) in ((cohort, labeling) for cohort in GROUPS["Six"] for labeling in labelings):
        is_creat = cohort.startswith("CREAT")
        for key in ("tag", "balanced", *([] if is_creat else ["high"]), "jev"):
            name, keeps = METHODS[key]
            in_dataset = sum(indexed[r["pmid"]] for r in rows if r["cohort"] == cohort)
            yield [cohort, labels, name, in_dataset, *accuracy_with_intervals(rows, (cohort,), keeps)]


def draw_panel(axis, rows, cohorts, panel):
    title, largest = panel

    def position(keeps):
        sensitivity, specificity = pooled_rates(rows, cohorts, keeps)
        return 100 - 100 * specificity, 100 * sensitivity

    axis.set(xlim=(0, largest), ylim=(LOWEST_SENSITIVITY, 100.4), yticks=range(LOWEST_SENSITIVITY, 101, 4), xlabel="1 − specificity (%)", ylabel="Sensitivity (%)")
    axis.set_title(title, loc="left", fontsize=16, color=INK, pad=8)
    axis.grid(color=GRID, lw=0.7)
    axis.set_axisbelow(True)
    axis.tick_params(length=0, colors=MUTED)
    inset = axis.inset_axes([0.44, 0.11, 0.51, 0.52])
    inset.plot((0, 100), (0, 100), color=GRID, lw=1)
    curve = [position(keeps_by_score("1.16", cutoff)) for cutoff in range(101)] + [(0, 0)]
    axis.plot(*zip(*curve, strict=True), color=BLUE, lw=2, label="Jev 1.16.0")
    inset.plot(*zip(*curve, strict=True), color=BLUE, lw=2)
    axis.plot(*position(METHODS["jev"][1]), "o", color=BLUE, ms=9, mec="white", zorder=7, label="Jev 1.16.0, cutoff 0.12")
    for key, (marker, colour, name) in MARKERS.items():
        if key == "tag" or key in comparators(cohorts):
            axis.plot(*position(METHODS[key][1]), marker, color=colour, ms=8, mec="white", zorder=6, label=name)
    inset.set(xlim=(0, 100), ylim=(0, 101), xticks=(0, 100), yticks=(0, 100))
    inset.set_title("Full range", fontsize=14, color=MUTED, pad=3)
    inset.tick_params(length=0, labelsize=13, colors=MUTED)


def draw(rows, file_name, groups, panels):
    plt.rcParams.update({"font.family": ["Arial", "DejaVu Sans"], "font.size": 15, "axes.spines.top": False, "axes.spines.right": False})
    figure, axes = plt.subplots(1, 2, figsize=(12, 6.8))
    for axis, group in zip(axes, panels, strict=True):
        draw_panel(axis, rows, groups[group], panels[group])
    handles = {label: handle for axis in axes for handle, label in zip(*axis.get_legend_handles_labels(), strict=True)}
    figure.legend(handles.values(), handles.keys(), loc="upper center", ncol=3, frameon=False, fontsize=14)
    figure.tight_layout(rect=(0, 0, 1, 0.88), w_pad=3)
    figure.savefig(VALIDATION / "figures" / file_name, dpi=220, facecolor="white")
    plt.close(figure)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    scored = read_scores()
    tags = {(r["dataset"], r["pmid"]): r["rct_tag"] for r in scored}
    five = [{**r, "rct_tag": tags[r["cohort"], r["pmid"]]} for r in read_csv(sys.argv[1])]
    thrombectomy = thrombectomy_rows(sys.argv[2])
    indexed = {r["pmid"]: r["medline"] == "1" for r in scored}
    relabeled = five + thrombectomy
    as_distributed = five + [{**r, "corrected_rct": r["distributed_rct"]} for r in thrombectomy]
    header = ["datasets", "method", "cutoff", *ACCURACY_HEADER]
    outputs = (
        (relabeled, GROUPS, PANELS, "six_datasets.csv", "figure1.png"),
        (relabeled, EXTERNAL_GROUPS, EXTERNAL_PANELS, "external_datasets.csv", "figure2.png"),
        (as_distributed, GROUPS, PANELS, "six_datasets_labels_as_distributed.csv", "figureS4.png"),
    )
    for rows, groups, panels, table_name, figure_name in outputs:
        write_csv(table_name, header, table(rows, groups))
        draw(rows, figure_name, groups, panels)
        print((VALIDATION / "results" / table_name).read_text())
    write_csv("auc.csv", ["datasets", "labels", "records", "rct_reports", "auc", "auc_ci_low", "auc_ci_high"], areas(relabeled))
    has_abstract = {(r["dataset"], r["pmid"]): r["has_abstract"] == "1" for r in scored}
    write_csv("pooled_sensitivity_analyses.csv", ["datasets", "labels", "method", *ACCURACY_HEADER], pooled_sensitivity(relabeled, has_abstract))
    header = ["dataset", "labels", "method", "indexed", *ACCURACY_HEADER]
    write_csv("by_dataset.csv", header, by_dataset(relabeled, indexed))

if __name__ == "__main__":
    main()
