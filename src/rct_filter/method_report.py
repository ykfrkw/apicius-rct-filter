"""Purpose: Document the scoring conditions and the user's screening decision.
Inputs: Checked counts, import metadata, checkpoints and optional selection.
Outputs: English methods paragraph and corresponding structured report.
Depends: counts, eligibility, recipe, scoring, state and Python standard library.
"""

import json
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime

from . import __version__, recipe
from .counts import CompleteSearch, Counts
from .eligibility import has_abstract
from .scoring import Run
from .state import FileStore, Import

PRODUCT = "APICIUS RCT Filter"


def counted(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


def method_report(
    imported: Import,
    store: FileStore,
    run: Run,
    totals: Counts,
    cutoff: float | None,
    complete_search: CompleteSearch | None,
    *,
    is_recommended_cutoff_applied: bool = False,
) -> dict:
    """Say that nobody chose the cutoff when a tool applied its recommended one."""
    dates = {
        str(number): saved.scored_at.isoformat()
        for number, saved in store.entries.items()
        if saved.scored_at
    }
    resumed_ids = set(imported.resumed_ids)
    reused = {
        str(number): dates[str(number)]
        for number, saved in store.entries.items()
        if (saved.reused or number in resumed_ids)
        and saved.scored_at
        and number not in run.title_scores
    }
    held = Counter(item.hold_reason for item in run.records if item.hold_reason)
    methods = [
        (
            f"We used {PRODUCT} ({recipe.MODEL.replace('jev-', 'Jev ')}, "
            f"{'no cutoff' if cutoff is None else f'cutoff {cutoff}'}), version "
            f"{__version__}, to group records by matching DOI or PMID, "
            "retaining records with conflicting details for manual review."
        )
    ]
    if imported.lookup_enabled:
        methods.append(
            "We used identifier-based lookup in PubMed and Crossref where applicable to fill "
            "missing bibliographic fields and repeated duplicate detection."
        )
    unreadable = len(imported.unreadable)
    if unreadable:
        methods.append(
            f"{counted(unreadable, 'input record')} could not be read and "
            f"{'was' if unreadable == 1 else 'were'} not scored."
        )
    methods.append(
        f"We obtained scores for {totals.scored:,} of "
        f"{counted(totals.unique, 'unique record')} "
        f"using {recipe.MODEL} with a fixed question about randomized trials in humans. "
        "The model received the title, when available, and the full abstract. "
        "Scores are not probabilities."
    )
    by_title = sum(
        item.id in run.scores and not has_abstract(item) for item in run.records
    )
    if by_title:
        methods.append(
            f"These include {counted(by_title, 'record')} without an abstract, scored from the "
            "title alone and selected in the same way. Trials are easier to miss from "
            "the title alone."
        )
    titles = len(run.title_scores)
    unscored = held["no_abstract"]
    if unscored and not titles:
        methods.append(
            f"We kept {counted(unscored, 'record')} without an abstract for screening."
        )
    if titles:
        methods.append(
            f"For reference, we also scored {counted(titles, 'record')} without an abstract by "
            f"title alone. We kept {'it' if titles == 1 else 'these'} on hold for "
            f"screening whatever {'its score' if titles == 1 else 'their scores'}."
        )
    if reused:
        methods.append(f"We reused {counted(len(reused), 'previous score')}.")
    if cutoff is not None:
        choice = (
            f"We applied the cutoff of {cutoff} recommended by the tool."
            if is_recommended_cutoff_applied
            else f"The user selected a cutoff of {cutoff}."
        )
        methods.append(
            f"{choice} We retained scores at or above "
            f"this cutoff and {'the' if totals.held == 1 else 'all'} "
            f"{counted(totals.held, 'held record')} for screening. "
            f"We left out {counted(totals.below, 'record')} with "
            f"{'a score' if totals.below == 1 else 'scores'} below the cutoff."
        )
        if cutoff == recipe.RECOMMENDED_CUTOFF:
            methods.append(
                "The cutoff of 0.12 was chosen after testing and reviewing the results."
            )
    elif complete_search is not None:
        methods.append(
            "The user selected all records for screening without applying a cutoff."
        )
    else:
        methods.append(
            "No cutoff has been selected. All records remain available for screening."
        )
    selected_by = "user" if complete_search is not None else None
    if is_recommended_cutoff_applied:
        selected_by = "tool"
    return {
        "methods": " ".join(methods),
        "version": __version__,
        "model": recipe.MODEL,
        "question": recipe.question(),
        "recipe_id": recipe.recipe_id,
        "cutoff": cutoff,
        "selected_by": selected_by,
        "complete_search": complete_search,
        "counts": {
            **asdict(totals),
            "unreadable": unreadable,
            "identified": totals.rows + unreadable,
            "scored": totals.scored,
            "to_screen": totals.to_screen,
            "title_only_scored": by_title or titles,
        },
        "records_without_abstract": "scored by title"
        if imported.score_titles
        else "kept for screening",
        "hold_reasons": dict(held),
        "lookup_enabled": imported.lookup_enabled,
        "supplemented_fields": imported.sources,
        "unavailable": imported.unavailable,
        "notices": imported.notices,
        "unreadable_lines": imported.unreadable,
        "unused_lines": list(imported.unused),
        "imported_at": imported.created_at,
        "reported_at": datetime.now(UTC).isoformat(),
        "first_scored_at": min(dates.values(), default=None),
        "last_scored_at": max(dates.values(), default=None),
        "reused": len(reused),
        "reused_original_dates": reused,
    }


def report_text(report: dict) -> str:
    lines = ["Methods", "", report["methods"], "", "Scoring and screening details"]
    for name, value in report.items():
        if name == "methods":
            continue
        label = name if name == "recipe_id" else name.replace("_", " ").capitalize()
        if isinstance(value, dict):
            lines.append(label)
            lines.extend(
                f"  {key} = {json.dumps(item, ensure_ascii=False)}"
                for key, item in value.items()
            )
            if not value:
                lines.append("  None")
            continue
        lines.append(f"{label} = {value}")
    return "\n".join(lines) + "\n"
