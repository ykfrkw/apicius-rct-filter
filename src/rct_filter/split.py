"""Purpose: Select references for screening without rounding or rescoring.
Inputs: Unique records, scores keyed by record ID and an optional cutoff.
Outputs: Ordered selections for all five exports.
Depends: records and Python standard library.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite

from .records import Scores, UniqueRecord


@dataclass(frozen=True, slots=True)
class SplitResult:
    all_records: tuple[UniqueRecord, ...]
    at_or_above: tuple[UniqueRecord, ...]
    below: tuple[UniqueRecord, ...]
    held: tuple[UniqueRecord, ...]
    for_screening: tuple[UniqueRecord, ...]
    cutoff: float | None


def validate_probability(value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("Expected a numeric probability")
    if not 0 <= value <= 1 or not isfinite(value):
        raise ValueError("Probability must be finite and in [0, 1]")


def score_for(record: UniqueRecord, scores: Scores) -> float | None:
    """A stale score must never remove a held reference from screening."""
    if record.hold_reason is not None:
        return None
    score = scores.get(record.id)
    if score is not None:
        validate_probability(score)
    return score


def split(
    records: Iterable[UniqueRecord], scores: Scores, cutoff: float | None = None
) -> SplitResult:
    """Keep scored references and holds in input order when no cutoff is selected."""
    if cutoff is not None:
        validate_probability(cutoff)
    all_records = tuple(records)
    at_or_above = []
    below = []
    held = []
    for_screening = []
    for record in all_records:
        score = score_for(record, scores)
        if score is None:
            held.append(record)
            for_screening.append(record)
            continue
        if cutoff is not None and score < cutoff:
            below.append(record)
            continue
        at_or_above.append(record)
        for_screening.append(record)
    return SplitResult(
        all_records,
        tuple(at_or_above),
        tuple(below),
        tuple(held),
        tuple(for_screening),
        cutoff,
    )
