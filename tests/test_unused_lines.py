"""Purpose: Count only damaged references, not surrounding text, as identified.
Inputs: Exports with preambles, prose, damaged records and PubMed text.
Outputs: Assertions on record counts, visible unused lines and grouping.
Depends: pytest, engine modules and test_cli fixtures.
"""

import pytest
from test_cli import read_csv, report
from test_import_losses import PUBMED

from rct_filter.cli import main
from rct_filter.parsers import parse


@pytest.mark.parametrize(
    "content, rows, damaged, unused",
    [
        ("Provider: X\nContent: text\n\nTY  - JOUR\nTI  - A\nER  -\n", 1, [], [1, 2]),
        ("TY  - JOUR\nTI  - A\nER  -\nTY  - JOUR\nDO  - bad\nER  -", 1, [4], []),
        ("PMID- 1\n\nPMID- 2\nbroken\n\nstray\nPMID- 3", 2, [4], [6]),
        ("Export of 2020\ntitle,doi\nA,\nbroken\n,\n", 1, [4, 5], [1]),
        ("title,title\nA,B", 0, [], [1]),
        ("My list\n----\n5\n123456789\n10.1234/", 1, [4, 5], [1, 2]),
        ("Smith 2020;12\nSleep PMID: 5, PMID: 123456789", 1, [2], [1]),
        ("DOI: not available\nPMID: none\n6", 1, [], [1, 2]),
    ],
)
def test_only_damaged_references_count(content, rows, damaged, unused):
    result = parse(content.encode())
    assert len(result.rows) == rows
    assert [item.row for item in result.unreadable_records] == damaged
    assert [item.row for item in result.unused] == unused
    assert len(result.unreadable) == len(damaged) + len(unused)


def test_continuation_lines_of_a_damaged_field_do_not_count():
    content = 'title,abstract\nA,"One\ntwo\nthree",x,y\nB,Text'
    result = parse(content.encode())
    assert [row.title for row in result.rows] == ["B"]
    assert [item.row for item in result.unreadable_records] == [2, 4]
    assert [item.row for item in result.unused] == [3]


def test_pubmed_text_has_one_row_per_article():
    result = parse(PUBMED.encode())
    assert [(row.row, row.doi, row.pmid) for row in result.rows] == [
        (1, "10.1111/jsr.13000", "31912345"),
        (16, None, "30000001"),
    ]
    assert not result.unreadable
    assert "A trial of sleep restriction" in result.rows[0].raw


def test_doi_in_citation_is_used_and_mentions_stay_visible():
    content = (
        "1. Sleep. 2019;42(3):1. doi:\n10.1234/a.\n\nTitle.\n\n"
        "Comment in\n    Sleep. 2020;1:2. doi: 10.1234/other.\n\nPMID: 7\n"
    )
    result = parse(content.encode())
    assert [(row.doi, row.pmid) for row in result.rows] == [("10.1234/a", "7")]
    assert [item.row for item in result.unused] == [7]
    assert not result.unreadable_records


@pytest.mark.parametrize(
    "content, identifiers",
    [
        ("1. Sleep. 2019.\n\nPMID: 7\n\nPMID: 8\n", {"7", "8"}),
        (
            "1. Sleep. doi: 10.1234/a\n\nDOI: 10.1234/b\nPMID: 7\n",
            {"10.1234/a", "10.1234/b", "7"},
        ),
        (
            "1. Sleep. 2019.\n\nDOI: 10.1234/a\n\nSleep. 2020.\n\nPMID: 8\n",
            {"10.1234/a", "8"},
        ),
        (
            "1. Sleep.\n\n2. A listed aim.\n\nPMID: 7\n\n2. Sleep.\n\nPMID: 8\n",
            {"7", "8"},
        ),
    ],
)
def test_unclear_groups_keep_every_identifier_apart(content, identifiers):
    result = parse(content.encode())
    assert {row.doi or row.pmid for row in result.rows} == identifiers
    assert len(result.rows) == len(identifiers)
    assert not result.unreadable_records


@pytest.mark.parametrize("lines, flagged", [(2, []), (3, [2])])
def test_long_multiline_title_gets_a_warning_without_counting(lines, flagged):
    title = "\n".join(f"Title {number}" for number in range(lines))
    result = parse(f'title\n"{title}"\nLast'.encode())
    assert len(result.rows) == 2 and not result.unreadable_records
    assert [item.row for item in result.unused] == flagged


def test_command_separates_unused_lines(workspace, capsys):
    source, folder = workspace
    source.write_text("Exported\ntitle,abstract\nTrial,\nbroken")
    main(["score", source.name, "--no-lookup", "--yes"], transport=object())
    error = capsys.readouterr().err
    assert "Unreadable records at lines: 4" in error
    assert "Lines not used: 1" in error
    assert main(["split", folder.name, "--all", "--complete-search", "yes"]) == 0
    flow = {row["Item"]: row["Count"] for row in read_csv(folder / "prisma-counts.csv")}
    assert flow["Records identified"] == "2" and flow["Unreadable records"] == "1"
    details = report(folder)
    assert details["unreadable_lines"] == [4] and details["unused_lines"] == [1]
