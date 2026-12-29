"""Purpose: Check reference accounting and derive PRISMA values.
Inputs: Import totals, a screening split and complete-search confirmation.
Outputs: Checked counts and flow diagram fields with explicit missing values.
Depends: split and Python standard library.
"""

from dataclasses import dataclass
from typing import Literal

from .split import SplitResult, validate_probability

type CompleteSearch = Literal["yes", "no", "unknown"]


@dataclass(frozen=True, slots=True)
class Counts:
    rows: int
    duplicates: int
    unique: int
    at_or_above: int
    below: int
    held: int
    unreadable: int = 0

    def __post_init__(self) -> None:
        totals = (
            self.rows,
            self.duplicates,
            self.unique,
            self.at_or_above,
            self.below,
            self.held,
            self.unreadable,
        )
        if any(type(total) is not int or total < 0 for total in totals):
            raise ValueError("Counts must be non-negative integers")
        if self.rows != self.duplicates + self.unique:
            raise ValueError("rows must equal duplicates + unique")
        if self.unique != self.at_or_above + self.below + self.held:
            raise ValueError("unique must equal at_or_above + below + held")

    @property
    def identified(self) -> int:
        return self.rows + self.unreadable

    @property
    def scored(self) -> int:
        return self.at_or_above + self.below

    @property
    def to_screen(self) -> int:
        return self.at_or_above + self.held


@dataclass(frozen=True, slots=True)
class PrismaCounts:
    complete_search: CompleteSearch | None
    records_identified: int | None
    duplicates_removed: int
    removed_by_automation: int | None
    records_to_screen: int
    removed_for_other_reasons: int | None = None
    records_actually_screened: int | None = None
    unreadable: int = 0


def counts(rows: int, result: SplitResult, unreadable: int = 0) -> Counts:
    """Check the independently observed imported, grouped and screened totals."""
    unique = len(result.all_records)
    duplicates = sum(len(record.rows) - 1 for record in result.all_records)
    totals = Counts(
        rows,
        duplicates,
        unique,
        len(result.at_or_above),
        len(result.below),
        len(result.held),
        unreadable,
    )
    if len(result.for_screening) != totals.to_screen:
        raise ValueError("Screening must include at_or_above + held")
    return totals


def prisma(
    totals: Counts, complete_search: CompleteSearch | None, cutoff: float | None
) -> PrismaCounts:
    if complete_search not in ("yes", "no", "unknown", None):
        raise ValueError("Invalid complete-search response")
    if cutoff is not None:
        validate_probability(cutoff)
    return PrismaCounts(
        complete_search,
        totals.identified if complete_search == "yes" else None,
        totals.duplicates,
        totals.below if cutoff is not None else None,
        totals.to_screen if cutoff is not None else totals.unique,
        unreadable=totals.unreadable,
    )
