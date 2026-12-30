"""Purpose: Draw ROC curves of the five datasets other than thrombectomy (not in the paper).
Inputs:  ../results/roc_points.csv, made by reproduce_results.py.
Outputs: ../figures/{figureS1,figureS3}.{png,svg}.
Depends: Python 3.12, matplotlib. The font is Arial where it is installed."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from benchmark import VALIDATION, read_csv

ROC_POINTS = read_csv(VALIDATION / "results" / "roc_points.csv")
INK, MUTED, GRID, BLUE, ORANGE = "#1f1f1d", "#66655f", "#e4e3de", "#257de0", "#f47230"
LOWEST_SENSITIVITY = 90
# Group: (title, largest false-positive rate shown, {matched cutoff: position of its label}).
PANELS = {
    "Five": ("A  All five datasets", 25, {"0.3": (6.5, 97.6)}),
    "Three unconditioned": ("B  Three datasets not preselected", 35, {"0.31": (5, 97.7), "0.18": (6, 98.5)}),
}
plt.rcParams.update({"font.family": ["Arial", "DejaVu Sans"], "font.size": 15, "svg.fonttype": "path"})
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False})


def curve(group, method):
    """(100 - specificity, sensitivity, cutoff) for one method, in percent."""
    rows = [r for r in ROC_POINTS if r["set"] == group and r["method"] == method]
    return [(100 - 100 * float(r["specificity"]), 100 * float(r["sensitivity"]), r["cutoff"]) for r in rows]


def point(group, method, cutoff=""):
    return next(p[:2] for p in curve(group, method) if p[2] == cutoff)


def draw_curve(axis, group, method, colour, **style):
    points = [p[:2] for p in curve(group, method)] + [(0, 0)]
    axis.plot(*zip(*points, strict=True), color=colour, **style)


def draw_frame(axis, title, largest):
    axis.set(xlim=(0, largest), ylim=(LOWEST_SENSITIVITY, 100.3), yticks=range(LOWEST_SENSITIVITY, 101, 2))
    axis.set(xlabel="1 − specificity (%)", ylabel="Sensitivity (%)")
    axis.set_title(title, loc="left", fontsize=16, color=INK, pad=8)
    axis.grid(color=GRID, lw=0.7)
    axis.set_axisbelow(True)
    axis.tick_params(length=0, colors=MUTED)


def draw_filters(axis, group):
    axis.plot(*point(group, "balanced"), "s", color=INK, ms=8, mec="white", zorder=6, label="Cochrane balanced filter")
    if group == "Three unconditioned":
        high = point(group, "high-sensitivity")
        axis.plot(*high, "^", color=MUTED, ms=9, mec="white", zorder=6, label="Cochrane high-sensitivity filter")


def draw_full_range(axis, group, colours):
    inset = axis.inset_axes([0.44, 0.11, 0.51, 0.52])
    inset.plot((0, 100), (0, 100), color=GRID, lw=1)
    for method, colour in colours.items():
        draw_curve(inset, group, method, colour, lw=2)
    inset.set(xlim=(0, 100), ylim=(0, 101), xticks=(0, 100), yticks=(0, 100))
    inset.set_title("Full range", fontsize=14, color=MUTED, pad=3)
    inset.tick_params(length=0, labelsize=13, colors=MUTED)


def draw_matched(axis, group, labels):
    for index, (cutoff, position) in enumerate(labels.items()):
        at = point(group, "Jev 1.16", cutoff)
        label = "Jev 1.16.0, sensitivity-matched cutoff" if index == 0 else None
        axis.plot(*at, "D", color="white", mec=BLUE, mew=1.5, ms=6.5, zorder=8, label=label)
        arrow = {"arrowstyle": "-", "color": MUTED, "lw": 0.7}
        axis.annotate(f"{float(cutoff):.2f}", at, position, color=INK, fontsize=13, va="center", arrowprops=arrow)


def save(figure, name):
    handles = {label: h for axis in figure.axes for h, label in zip(*axis.get_legend_handles_labels(), strict=True)}
    figure.legend(handles.values(), handles.keys(), loc="upper center", ncol=3, frameon=False, fontsize=14)
    figure.tight_layout(rect=(0, 0, 1, 0.89), w_pad=3)
    for kind in ("png", "svg"):
        figure.savefig(VALIDATION / "figures" / f"{name}.{kind}", dpi=220, facecolor="white")


def figure_s3():
    figure, axes = plt.subplots(1, 2, figsize=(12, 6.6))
    for axis, (group, (title, largest, labels)) in zip(axes, PANELS.items(), strict=True):
        draw_frame(axis, title, largest)
        draw_curve(axis, group, "Jev 1.16", BLUE, lw=2, label="Jev 1.16.0")
        draw_filters(axis, group)
        recommended = point(group, "Jev 1.16", "0.12")
        axis.plot(*recommended, "o", color=BLUE, ms=9, mec="white", zorder=7, label="Jev 1.16.0, cutoff 0.12")
        draw_matched(axis, group, labels)
        draw_full_range(axis, group, {"Jev 1.16": BLUE})
    save(figure, "figureS3")


def figure_s1():
    figure, axes = plt.subplots(1, 2, figsize=(12, 6.6))
    versions = {"Jev 1.14": (ORANGE, "o"), "Jev 1.16": (BLUE, "D")}
    for axis, (group, (title, largest, _)) in zip(axes, PANELS.items(), strict=True):
        draw_frame(axis, title, largest)
        for method, (colour, marker) in versions.items():
            draw_curve(axis, group, method, colour, lw=2, label=f"{method}.0")
            label = f"{method}.0, cutoff 0.12"
            axis.plot(*point(group, method, "0.12"), marker, color=colour, ms=8, mec="white", zorder=7, label=label)
        draw_filters(axis, group)
        draw_full_range(axis, group, {method: colour for method, (colour, _) in versions.items()})
    save(figure, "figureS1")


if __name__ == "__main__":
    figure_s1()
    figure_s3()
