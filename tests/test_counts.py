"""Purpose: Verify unrounded splitting, screening totals and PRISMA reporting.
Inputs: Boundary scores, complete-search responses and damaged totals.
Outputs: Assertions for every partition and optional diagram value.
Depends: pytest, counts, records, split and Python standard library.
"""

import math
from dataclasses import replace

import pytest

from rct_filter.counts import Counts, counts, prisma
from rct_filter.deduplicate import deduplicate
from rct_filter.records import SourceRow
from rct_filter.split import split

RECORDS = deduplicate(
    SourceRow(number, "csv", abstract="Study") for number in range(1, 6)
)
SCORES = {1: math.nextafter(0.12, 0), 2: None, 3: 0.12, 5: math.nextafter(0.12, 1)}


def test_exact_threshold_and_screening_order():
    result = split(RECORDS, SCORES, 0.12)
    assert result.at_or_above == (RECORDS[2], RECORDS[4])
    assert result.below == (RECORDS[0],)
    assert result.held == (RECORDS[1], RECORDS[3])
    assert result.for_screening == RECORDS[1:]
    assert result.all_records == RECORDS
    assert counts(5, result) == Counts(5, 0, 5, 2, 1, 2)


@pytest.mark.parametrize(("cutoff", "below"), [(0, 0), (1, 1), (None, 0)])
def test_endpoints_and_unfiltered(cutoff, below):
    result = split(RECORDS, {1: 0, 2: 1}, cutoff)
    assert len(result.below) == below
    assert result.for_screening == RECORDS[below:]
    assert result.held == RECORDS[2:]
    assert result.at_or_above == RECORDS[below:2]


@pytest.mark.parametrize("invalid", [-0.001, 1.00001, math.inf, -math.inf, math.nan])
def test_invalid_probability_rejected_even_on_empty_input(invalid):
    with pytest.raises(ValueError):
        split([], {}, invalid)
    with pytest.raises(ValueError):
        split(RECORDS, {1: invalid}, 0)
    with pytest.raises(ValueError):
        prisma(Counts(0, 0, 0, 0, 0, 0), "yes", invalid)


@pytest.mark.parametrize("invalid", ["0.12", False, True])
def test_invalid_cutoff_type(invalid):
    with pytest.raises(TypeError):
        split([], {}, invalid)


@pytest.mark.parametrize(
    "totals",
    [
        (3, 1, 1, 1, 0, 0),
        (3, 1, 2, 1, 0, 0),
        (1, -1, 2, 1, 1, 0),
        (0.5, 0.5, 0, 0, 0, 0),
    ],
)
def test_inconsistent_or_invalid_counts(totals):
    with pytest.raises(ValueError):
        Counts(*totals)


def test_independent_totals_and_selection_checked():
    result = split(RECORDS, SCORES, 0.12)
    with pytest.raises(ValueError, match="rows"):
        counts(4, result)
    with pytest.raises(ValueError, match="Screening"):
        counts(5, replace(result, for_screening=result.at_or_above))


@pytest.mark.parametrize("answer", ["yes", "no", "unknown", None])
@pytest.mark.parametrize("cutoff", [0, 0.12, None])
def test_prisma_unknown_unrecorded_zero_and_not_applied(answer, cutoff):
    totals = counts(5, split(RECORDS, SCORES, cutoff))
    flow = prisma(totals, answer, cutoff)
    assert flow.complete_search == answer
    assert flow.records_identified == (5 if answer == "yes" else None)
    assert flow.duplicates_removed == 0
    assert flow.removed_by_automation == {None: None, 0: 0, 0.12: 1}[cutoff]
    assert flow.records_to_screen == (4 if cutoff == 0.12 else 5)
    assert flow.removed_for_other_reasons is None
    assert flow.records_actually_screened is None


def test_empty_totals_and_invalid_search_answer():
    totals = counts(0, split([], {}, None))
    assert totals == Counts(0, 0, 0, 0, 0, 0)
    assert prisma(totals, "yes", None).records_identified == 0
    with pytest.raises(ValueError):
        prisma(totals, "maybe", None)


@pytest.mark.parametrize(
    "reason",
    [
        "no_abstract",
        "conflicting_details",
        "failed",
        "uncertain",
        "too_long",
        "not_scored",
    ],
)
def test_explicit_hold_prevents_exclusion_by_stale_score(reason):
    reference = replace(RECORDS[0], hold_reason=reason)
    result = split([reference], {reference.id: 0}, 0.12)
    assert result.held == result.for_screening == (reference,)
    assert not result.below
