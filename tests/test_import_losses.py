"""Purpose: Ensure that damaged or free-text input never loses references silently.
Inputs: CSV with unclosed quotes, PubMed text and hostile spreadsheet cells.
Outputs: Assertions for recovered rows, diagnostics, totals and safe exports.
Depends: pytest, engine modules, test_cli fixtures and Python standard library.
"""

import csv
import io

import pytest
from test_cli import read_csv, report

from rct_filter.cli import main
from rct_filter.counts import Counts, counts, prisma
from rct_filter.deduplicate import deduplicate
from rct_filter.exports import export_csv
from rct_filter.parsers import parse
from rct_filter.records import SourceRow
from rct_filter.split import split
from rct_filter.transport import Response


@pytest.mark.parametrize("delimiter", [",", "\t", ";"])
@pytest.mark.parametrize(
    "lines, titles, unreadable",
    [
        (["title,abstract", '"Lost,A', "Second,B", 'Third",C', "Last,D"], 3, [2]),
        (["title,abstract", '"Lost,A', 'Third",C', "Last,D"], 2, [2]),
        (["title,abstract", '"Lost,A', "Second,B", 'Third",C,D', "Last,E"], 2, [2, 4]),
        (["title,doi", '"Lost', "Second,10.1234/b", 'Third",10.1234/c'], 2, [2]),
        (["title,abstract,pmid,year", 'Lost,"A,1,2020', "Second,B,2,2021"], 1, [2]),
        (
            ["title,abstract,note,x", 'Lost,"A,1,2', "Second,B,3,4", 'Third,C",5,6'],
            2,
            [2],
        ),
    ],
)
def test_unclosed_quote_reports_or_recovers_every_line(
    delimiter, lines, titles, unreadable
):
    result = parse("\n".join(lines).replace(",", delimiter).encode(), "list.csv")
    assert [issue.row for issue in result.unreadable] == unreadable
    assert len(result.rows) == titles
    covered = {item.row for item in (*result.rows, *result.unreadable)}
    assert covered == set(range(2, len(lines) + 1))


@pytest.mark.parametrize(
    "abstract",
    [
        "Methods, in brief\nResults, as planned\nConclusion, none",
        "Background\nMethods, in brief\nResults, as planned",
        "We enrolled adults for 12 weeks,\n60 per group",
        "One,two\nthree",
        "We enrolled\nup to 1,000 adults\nin total",
        "One\n\nTwo",
        'He said "yes, always"\nand left, alone',
    ],
)
@pytest.mark.parametrize("columns", [2, 3])
def test_valid_multiline_fields_stay_one_record(abstract, columns):
    stream = io.StringIO(newline="")
    csv.writer(stream).writerows(
        [
            ["title", "abstract", "pmid"][:columns],
            ["First, one", abstract, "5"][:columns],
            ["Next", "Text", "6"][:columns],
        ]
    )
    result = parse(stream.getvalue().encode())
    assert not result.unreadable
    assert [row.abstract for row in result.rows] == [abstract, "Text"]


PUBMED = """1. J Sleep Res. 2020 Dec;29(6):13000. doi: 10.1111/jsr.13000. Epub 2020 Jan 5.

A trial of sleep restriction in
2020

Author A(1), Author B(2).

Abstract

We assigned 120 adults for 12 weeks, 60 per group, during 2018
2019.

DOI: 10.1111/jsr.13000
PMID: 31912345 [Indexed for MEDLINE]

2. Sleep. 2019;42(3):101-110.

Another trial.

PMID: 30000001
"""


def test_pubmed_text_uses_labelled_identifiers_only():
    result = parse(PUBMED.encode(), "abstract-set.txt")
    assert [row.pmid for row in result.rows if row.pmid] == ["31912345", "30000001"]
    assert {row.doi for row in result.rows if row.doi} == {"10.1111/jsr.13000"}
    assert not result.unreadable


@pytest.mark.parametrize(
    "text, expected, unreadable",
    [
        ("Smith 2020;12:345-50", [], [1]),
        ("Sleep 2020, PMID: 5", ["5"], []),
        ("Sleep 31912345, PMID: 5", ["5"], [1]),
        ("1. PMID: 5\n2. PMID: 6", ["5", "6"], []),
        ("12 123a 13", ["12", "13"], [1]),
        ("12, 13\n14", ["12", "13", "14"], []),
        ("123456789 987654321", [], [1, 1]),
    ],
)
def test_bare_numbers_need_a_line_of_identifiers(text, expected, unreadable):
    result = parse(text.encode())
    assert [row.pmid for row in result.rows] == expected
    assert [issue.row for issue in result.unreadable] == unreadable


def test_identified_records_include_unreadable_and_balance():
    imported = parse(b"title,abstract,pmid\nA,x,1\nA,x,1\nB,y,2\nbroken\nC,,3")
    records = deduplicate(imported.rows)
    result = split(records, {1: 0.5, 3: 0.1}, 0.12)
    totals = counts(len(imported.rows), result, len(imported.unreadable))
    assert totals == Counts(4, 1, 3, 1, 1, 1, unreadable=1)
    assert totals.identified == 5
    flow = prisma(totals, "yes", 0.12)
    assert (flow.records_identified, flow.unreadable) == (5, 1)
    assert (flow.duplicates_removed, flow.removed_by_automation) == (1, 1)
    assert flow.records_identified == (
        flow.unreadable
        + flow.duplicates_removed
        + flow.removed_by_automation
        + flow.records_to_screen
    )
    assert prisma(totals, "no", 0.12).unreadable == 1


@pytest.mark.parametrize("invalid", [-1, 0.5, True])
def test_invalid_unreadable_total(invalid):
    with pytest.raises(ValueError):
        Counts(0, 0, 0, 0, 0, 0, unreadable=invalid)


def test_command_reports_unreadable_separately(workspace):
    source, folder = workspace
    source.write_text("title,abstract\nTrial,\nBroken,Row,Extra")

    class Offline:
        def send(self, request):
            return Response(500)

    assert main(["score", source.name, "--no-lookup"], transport=Offline()) == 1
    assert main(["split", folder.name, "--all", "--complete-search", "yes"]) == 0
    flow = {row["Item"]: row["Count"] for row in read_csv(folder / "prisma-counts.csv")}
    assert flow["Records identified"] == "2" and flow["Unreadable records"] == "1"
    assert flow["Duplicates removed"] == "0" and flow["Records to screen"] == "1"
    details = report(folder)
    assert details["counts"]["unreadable"] == 1
    assert details["counts"]["identified"] == 2
    assert "1 input record could not be read" in details["methods"]


@pytest.mark.parametrize("space", ["", " ", "\u00a0", "\u3000", "\u200b", "\ufeff"])
@pytest.mark.parametrize("sign", "=+-@＝＋－＠")
def test_disguised_formulas_are_escaped(space, sign):
    value = f"{space}{sign}SUM(1)"
    output = export_csv(deduplicate([SourceRow(1, "csv", value, "Text")]), {}, "model")
    (row,) = csv.DictReader(io.StringIO(output.removeprefix("\ufeff"), newline=""))
    assert row["title"] == "'" + value


def test_export_has_one_byte_order_mark_and_reads_back():
    original = deduplicate(
        parse('title,abstract,pmid\n試験,"一行目\n二行目",7\n次,,8'.encode()).rows
    )
    output = export_csv(original, {1: 0.5}, "model")
    assert output.startswith("\ufeffid,title,") and output.count("\ufeff") == 1
    result = parse(output.encode(), "all-scores.csv")
    assert not result.unreadable
    assert [(row.title, row.abstract, row.pmid) for row in result.rows] == [
        ("試験", "一行目\n二行目", "7"),
        ("次", None, "8"),
    ]
