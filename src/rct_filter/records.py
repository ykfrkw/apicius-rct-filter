"""Purpose: Retain source references and their relationship to unique records.
Inputs: Physical line numbers, original fields and normalized identifiers.
Outputs: Immutable record and import result containers.
Depends: Python standard library.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

type HoldReason = Literal[
    "no_abstract",
    "conflicting_details",
    "too_long",
    "failed",
    "uncertain",
    "not_scored",
]


@dataclass(frozen=True, slots=True)
class SourceRow:
    """Keep the one-based starting line, including for multiline references."""

    row: int
    format: str
    title: str | None = None
    abstract: str | None = None
    year: str | None = None
    journal: str | None = None
    authors: tuple[str, ...] = ()
    doi: str | None = None
    pmid: str | None = None
    raw: str = ""


@dataclass(frozen=True, slots=True)
class Unreadable:
    """Text outside references is shown to the user but is not a record."""

    row: int
    reason: str
    is_record: bool = True


@dataclass(frozen=True, slots=True)
class ParseResult:
    rows: tuple[SourceRow, ...]
    unreadable: tuple[Unreadable, ...]
    # Physical lines of the file, so that a caller can number several files in one run.
    lines: int = field(default=0, compare=False)

    @property
    def unreadable_records(self) -> tuple[Unreadable, ...]:
        return tuple(item for item in self.unreadable if item.is_record)

    @property
    def unused(self) -> tuple[Unreadable, ...]:
        return tuple(item for item in self.unreadable if not item.is_record)


@dataclass(frozen=True, slots=True)
class UniqueRecord:
    """Use the first input position as ID since one line may contain many IDs."""

    id: int
    rows: tuple[SourceRow, ...]
    title: str | None = None
    abstract: str | None = None
    doi: str | None = None
    pmid: str | None = None
    hold_reason: HoldReason | None = None
    provenance: Mapping[str, int] = field(default_factory=dict)


type Scores = Mapping[int, float | None]
