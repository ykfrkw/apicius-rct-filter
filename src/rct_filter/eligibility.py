"""Purpose: Tell which references are scored, with an abstract or by title alone.
Inputs: Unique records before or after scoring.
Outputs: Eligibility checks and the number of records of each kind.
Depends: records and Python standard library.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from .records import UniqueRecord


@dataclass(frozen=True, slots=True)
class Workload:
    """How many records have an abstract to score, and how many only a title."""

    scorable: int
    title_only: int


def has_abstract(record: UniqueRecord) -> bool:
    return bool(record.abstract and record.abstract.strip())


def is_scorable(record: UniqueRecord) -> bool:
    return has_abstract(record) and record.hold_reason not in {
        "conflicting_details",
        "too_long",
        "no_abstract",
    }


def is_title_only(record: UniqueRecord) -> bool:
    return (
        not has_abstract(record)
        and bool(record.title and record.title.strip())
        and record.hold_reason in {None, "no_abstract"}
    )


def is_requested(record: UniqueRecord, with_titles: bool) -> bool:
    """Whether a record is sent. Titles alone are sent only when the user chose so."""
    return is_scorable(record) or (with_titles and is_title_only(record))


def workload(records: Iterable[UniqueRecord]) -> Workload:
    items = tuple(records)
    return Workload(sum(map(is_scorable, items)), sum(map(is_title_only, items)))
