"""Purpose: Write screening, row mapping and flow diagram files atomically.
Inputs: A local import, scoring snapshot and optional selection.
Outputs: RIS, CSV, TXT and JSON files under one result folder.
Depends: counts, exports, method_report, recipe, scoring, split and state.
"""

import csv
import io
from pathlib import Path

from .counts import CompleteSearch, Counts, PrismaCounts, counts, prisma
from .exports import export_csv, export_ris
from .method_report import method_report, report_text
from .recipe import MODEL
from .scoring import Run
from .split import split
from .state import FileStore, Import, write_json, write_text


def _csv(header, rows) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue()


def _prisma(folder: Path, flow: PrismaCounts) -> None:
    identified = flow.records_identified
    if identified is None:
        identified = "Unknown" if flow.complete_search == "unknown" else "Not recorded"
    removed = flow.removed_by_automation
    rows = [
        ("Records identified", identified),
        ("Unreadable records", flow.unreadable),
        ("Duplicates removed", flow.duplicates_removed),
        ("Removed by automation tool", "Not applied" if removed is None else removed),
        ("Removed for other reasons", "Not recorded"),
        ("Records to screen", flow.records_to_screen),
        ("Records actually screened", "Not recorded"),
    ]
    write_text(folder / "prisma-counts.csv", _csv(("Item", "Count"), rows))
    write_text(
        folder / "prisma-counts.txt",
        "".join(f"{name}\t{value}\n" for name, value in rows),
    )


def save_results(
    folder: Path,
    imported: Import,
    store: FileStore,
    run: Run,
    cutoff: float | None = None,
    complete_search: CompleteSearch | None = None,
) -> Counts:
    groups = split(run.records, run.scores, cutoff)
    totals = counts(imported.rows, groups, len(imported.unreadable))
    if complete_search is None:
        selections = {"all-scores": groups.all_records}
        mapping = sorted(
            (source.row, record.id) for record in run.records for source in record.rows
        )
        write_text(folder / "row-map.csv", _csv(("source_row", "record_id"), mapping))
    else:
        selections = {
            "for-screening": groups.for_screening,
            "left-out": groups.below,
            "at-or-above": groups.at_or_above,
            "held": groups.held,
        }
        _prisma(folder, prisma(totals, complete_search, cutoff))

    scores = run.scores, MODEL, run.title_scores
    for name, records in selections.items():
        write_text(folder / f"{name}.ris", export_ris(records, *scores))
        write_text(folder / f"{name}.csv", export_csv(records, *scores))
    report = method_report(imported, store, run, totals, cutoff, complete_search)
    write_text(folder / "method-report.txt", report_text(report))
    write_json(folder / "method-report.json", report)
    return totals
