"""Purpose: Recalculate Table 1, Tables S18 and S19, Figure 1 and Figure S4 of the paper (six datasets).
Inputs:  1 = reference_local.csv, made by reconstruct_reference.py; 2 = the thrombectomy dataset, your own download
         (zip file or Final_evaluation.xlsx); ../data/{pubmed_tags,thrombectomy}.csv.
Outputs: ../results/{table1,table_s18,table_s19}.csv and ../figures/{figure1,figureS4}.png. Pooled counts and rates only.
Depends: Python 3.12, openpyxl, matplotlib. No model is called.

Example: python reproduce_six_datasets.py reference_local.csv thrombectomy.zip
"""
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from benchmark import (
    ACCURACY_HEADER,
    DATA,
    FIVE,
    VALIDATION,
    accuracy_with_intervals,
    keeps_by_filter,
    keeps_by_score,
    matched_cutoff,
    pooled_rates,
    read_csv,
    write_csv,
)
from thrombectomy import thrombectomy_rows

GROUPS = {"Six": (*FIVE, "Thrombectomy"), "Four": (*FIVE[:3], "Thrombectomy")}
RECOMMENDED = 12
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


def comparators(group):
    """The high-sensitivity filter cannot be evaluated in the CREAT datasets."""
    return ["balanced", "high"] if group == "Four" else ["balanced"]


def table(rows):
    for group, cohorts in GROUPS.items():
        for key in ("tag", *comparators(group), "jev"):
            name, keeps = METHODS[key]
            yield [group, name, "0.12" if key == "jev" else "", *accuracy_with_intervals(rows, cohorts, keeps)]
        for key in comparators(group):
            cutoff = matched_cutoff(rows, cohorts, METHODS[key][1])
            yield [group, MATCHED[key], f"{cutoff / 100:.2f}", *accuracy_with_intervals(rows, cohorts, keeps_by_score("1.16", cutoff))]


def table_s18(relabeled, as_distributed, indexed):
    """Each dataset on its own, with the PubMed RCT tag."""
    parts = [(cohort, "155 confirmed changes applied", relabeled) for cohort in FIVE]
    parts += [("Thrombectomy", "as distributed", as_distributed), ("Thrombectomy", "27 protocols relabeled", relabeled)]
    for cohort, labels, rows in parts:
        is_creat = cohort.startswith("CREAT")
        for key in ("tag", "balanced", *([] if is_creat else ["high"]), "jev"):
            name, keeps = METHODS[key]
            in_dataset = sum(indexed[r["pmid"]] for r in rows if r["cohort"] == cohort)
            yield [cohort, labels, name, in_dataset, *accuracy_with_intervals(rows, (cohort,), keeps)]


def draw_panel(axis, rows, group):
    title, largest = PANELS[group]
    cohorts = GROUPS[group]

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
        if key == "tag" or key in comparators(group):
            axis.plot(*position(METHODS[key][1]), marker, color=colour, ms=8, mec="white", zorder=6, label=name)
    inset.set(xlim=(0, 100), ylim=(0, 101), xticks=(0, 100), yticks=(0, 100))
    inset.set_title("Full range", fontsize=14, color=MUTED, pad=3)
    inset.tick_params(length=0, labelsize=13, colors=MUTED)


def draw(rows, file_name):
    plt.rcParams.update({"font.family": ["Arial", "DejaVu Sans"], "font.size": 15, "axes.spines.top": False, "axes.spines.right": False})
    figure, axes = plt.subplots(1, 2, figsize=(12, 6.8))
    for axis, group in zip(axes, PANELS, strict=True):
        draw_panel(axis, rows, group)
    handles = {label: handle for axis in axes for handle, label in zip(*axis.get_legend_handles_labels(), strict=True)}
    figure.legend(handles.values(), handles.keys(), loc="upper center", ncol=3, frameon=False, fontsize=14)
    figure.tight_layout(rect=(0, 0, 1, 0.88), w_pad=3)
    figure.savefig(VALIDATION / "figures" / file_name, dpi=220, facecolor="white")
    plt.close(figure)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    looked_up = read_csv(DATA / "pubmed_tags.csv")
    tags = {r["pmid"]: r["rct_tag"] for r in looked_up}
    five = [{**r, "rct_tag": tags[r["pmid"]]} for r in read_csv(sys.argv[1])]
    thrombectomy = thrombectomy_rows(sys.argv[2])
    indexed = {r["pmid"]: r["medline"] == "1" for r in [*looked_up, *thrombectomy]}
    relabeled = five + thrombectomy
    as_distributed = five + [{**r, "corrected_rct": r["distributed_rct"]} for r in relabeled[len(five):]]
    for rows, table_name, figure_name in ((relabeled, "table1.csv", "figure1.png"), (as_distributed, "table_s19.csv", "figureS4.png")):
        write_csv(table_name, ["datasets", "method", "cutoff", *ACCURACY_HEADER], table(rows))
        draw(rows, figure_name)
        print((VALIDATION / "results" / table_name).read_text())
    header = ["dataset", "labels", "method", "indexed", *ACCURACY_HEADER]
    write_csv("table_s18.csv", header, table_s18(relabeled, as_distributed, indexed))


if __name__ == "__main__":
    main()
