"""Purpose: Verify transitive identity, conflict handling and source attribution.
Inputs: Synthetic references with missing, shared and contradictory fields.
Outputs: Assertions on record ordering, holds and provenance.
Depends: pytest, records, parsers and deduplicate.
"""

from dataclasses import FrozenInstanceError

import pytest

from rct_filter.deduplicate import deduplicate
from rct_filter.parsers import parse
from rct_filter.records import SourceRow


def test_late_bridge_merges_and_keeps_field_origins():
    rows = [
        SourceRow(2, "csv", doi="DOI:10.1234/a"),
        SourceRow(3, "csv", title="Unrelated"),
        SourceRow(4, "csv", pmid="2", title="Case: trial!", abstract="First words"),
        SourceRow(
            7,
            "csv",
            pmid="2",
            doi="10.1234/A",
            title="CASE TRIAL",
            abstract="FIRST WORDS.",
        ),
    ]
    first, other = deduplicate(rows)
    assert (first.id, other.id) == (1, 2)
    assert [row.row for row in first.rows] == [2, 4, 7]
    assert (first.doi, first.pmid) == ("10.1234/a", "2")
    assert (first.title, first.abstract) == ("Case: trial!", "First words")
    assert first.provenance == {"title": 4, "abstract": 4, "doi": 2, "pmid": 4}
    assert first.hold_reason is None
    assert other.hold_reason == "no_abstract"
    assert rows[0].title is None
    with pytest.raises(FrozenInstanceError):
        first.title = "Rewritten"


@pytest.mark.parametrize(
    "conflict",
    [
        {"doi": "10.1234/b", "pmid": "2"},
        {"doi": "10.1234/a", "pmid": "3"},
        {"title": "Different title", "pmid": "2"},
    ],
)
def test_conflict_holds_every_member_without_cross_filling(conflict):
    rows = [
        SourceRow(1, "csv", doi="10.1234/a", title="A", abstract="Text"),
        SourceRow(2, "csv", abstract="Independent"),
        SourceRow(3, "csv", **conflict),
        SourceRow(4, "csv", doi="10.1234/a", pmid="2"),
    ]
    records = deduplicate(rows)
    assert [record.rows for record in records] == [(row,) for row in rows]
    assert [record.hold_reason for record in records] == [
        "conflicting_details",
        None,
        "conflicting_details",
        "conflicting_details",
    ]
    assert records[-1].title is None and records[-1].abstract is None


def test_no_fuzzy_matching_or_invalid_identity():
    rows = [
        SourceRow(1, "csv", title="Same", doi="bad"),
        SourceRow(2, "csv", title="Same", doi="bad"),
        SourceRow(3, "csv", title="Same", pmid="123"),
        SourceRow(4, "csv", title="Same", pmid="1234"),
    ]
    assert len(deduplicate(rows)) == 4


def test_all_duplicates_and_separate_identifiers_on_one_line():
    assert deduplicate([]) == ()
    (single,) = deduplicate(parse(b"123; 123; 123").rows)
    assert len(single.rows) == 3
    assert [record.id for record in deduplicate(parse(b"1 2 2 3").rows)] == [1, 2, 4]
