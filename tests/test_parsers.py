"""Purpose: Verify format detection, field extraction and local error recovery.
Inputs: Synthetic pasted identifiers, encoded files and damaged records.
Outputs: Assertions about readable references and physical source lines.
Depends: pytest, identifiers, parsers and Python standard library.
"""

import csv
import io
import json

import pytest

from rct_filter.identifiers import normalize_doi, normalize_pmid
from rct_filter.parsers import parse


@pytest.mark.parametrize(
    "value",
    [
        "10.1234/ABC(1)",
        "DOI: 10.1234/AbC(1).",
        "https://doi.org/10.1234/abc(1),",
        "http://DX.DOI.ORG/10.1234/ABC(1)).",
        "doi:10.1234/abc(1)。",
    ],
)
def test_doi_normalization(value):
    assert normalize_doi(value) == "10.1234/abc(1)"


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "10.123/x",
        "10.1234567890/y",
        "10.1234/",
        "10.1234/t wo",
        "11.1234/a",
        "https://example.org/10.1234/hi",
        "10.1234/\x00",
    ],
)
def test_invalid_doi(value):
    assert normalize_doi(value) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1", "1"),
        ("12345678", "12345678"),
        ("PMID: 0123.", "0123"),
        ("https://pubmed.ncbi.nlm.nih.gov/123/?format=pubmed", "123"),
        ("http://www.ncbi.nlm.nih.gov/pubmed/45/", "45"),
        (None, None),
        ("", None),
        ("123456789", None),
        ("123a", None),
        ("-23", None),
        ("１２３", None),
        ("x/123", None),
    ],
)
def test_pmid_normalization(value, expected):
    assert normalize_pmid(value) == expected


@pytest.mark.parametrize("content", [b"", b"   \r\n", b"\xef\xbb\xbf", b"title,doi\n"])
def test_empty_input(content):
    result = parse(content)
    assert not result.rows
    assert not result.unreadable


def test_identifier_list_keeps_valid_neighbors_and_positions():
    result = parse(b"1 2,3;\t12345678 123456789\nbad\nDOI: 10.1234/ABC. PMID: 5\n6")
    assert [(row.row, row.doi or row.pmid) for row in result.rows] == [
        (1, "1"),
        (1, "2"),
        (1, "3"),
        (1, "12345678"),
        (3, "10.1234/abc"),
        (3, "5"),
        (4, "6"),
    ]
    assert [issue.row for issue in result.unreadable] == [1, 2]
    assert all(issue.reason for issue in result.unreadable)


@pytest.mark.parametrize(
    "encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "cp1252"]
)
def test_encoding_detection(encoding):
    result = parse("Title,Abstract\r\nCafé,‘test’\r\n".encode(encoding))
    assert not result.unreadable
    assert (result.rows[0].title, result.rows[0].abstract) == ("Café", "‘test’")


def test_invalid_encoding_does_not_discard_valid_references():
    result = parse(b"\xef\xbb\xbftitle\nfirst\n\xff\nlast")
    assert [row.title for row in result.rows] == ["first", "last"]
    assert result.unreadable[0].row == 3


@pytest.mark.parametrize(
    ("title", "abstract", "date", "journal", "author"),
    [
        ("TI", "AB", "PY", "JO", "AU"),
        ("T1", "N2", "Y1", "JF", "A1"),
        ("CT", "N2", "DA", "T2", "AU"),
        ("BT", "AB", "PY", "JO", "AU"),
    ],
)
def test_ris_aliases_continuations_and_missing_end(
    title, abstract, date, journal, author
):
    original = (
        f"TY  - JOUR\r\n{title}  - The\r\n  trial\r\n{abstract}  - First\r\nsecond\r\n"
        f"{date}  - 2024/01/03\r\n{journal}  - Journal\r\n{author}  - Author A\r\n"
        f"{author}  - Author B\r\nDO  - DOI:10.1234/Test\r\n"
    )
    result = parse(original.encode())
    assert not result.unreadable
    (row,) = result.rows
    assert row.raw == original
    assert (row.title, row.abstract, row.doi) == (
        "The trial",
        "First second",
        "10.1234/test",
    )
    assert (row.year, row.journal, row.authors) == (
        "2024",
        "Journal",
        ("Author A", "Author B"),
    )


@pytest.mark.parametrize(
    ("tag", "value"),
    [
        ("AN", "PMID: 123"),
        ("ID", "PMID:123"),
        ("C1", "indexed PMID: 123."),
        ("UR", "https://pubmed.ncbi.nlm.nih.gov/123/"),
        ("M1", "PubMed ID: 123"),
    ],
)
def test_pmid_in_ris(tag, value):
    assert parse(f"TY  - JOUR\n{tag}  - {value}\nER  -".encode()).rows[0].pmid == "123"


def test_ris_resumes_after_damage_without_end_markers():
    result = parse(
        b"orphan\nTY  - JOUR\nTI  - A\nTY  - JOUR\nDO  - broken\nER  -\n"
        b"TY  - JOUR\nTI  - B"
    )
    assert [(row.row, row.title) for row in result.rows] == [(2, "A"), (7, "B")]
    assert [issue.row for issue in result.unreadable] == [1, 4]


@pytest.mark.parametrize("tag", ["LID", "AID"])
def test_nbib_continuation_and_doi(tag):
    content = (
        "PMID- 4321\nTI  - Trial\n      title\nAB  - Line 1\n      line 2\n"
        "DP  - 2022 Dec\nJT  - Full name\nTA  - Short\nFAU - First Author\nAU  - Author F\n"
        f"LID - 1234 [pii]\n{tag} - 10.1000/AbC [doi]\n"
    )
    (row,) = parse(content.encode()).rows
    assert row.raw == content
    assert (row.pmid, row.doi, row.title) == ("4321", "10.1000/abc", "Trial title")
    assert (row.journal, row.year, row.authors) == (
        "Full name",
        "2022",
        ("First Author",),
    )
    assert row.abstract == "Line 1 line 2"


def test_nbib_resumes_at_next_record():
    result = parse(b"PMID- 1\n\nPMID- bad\nbroken\nPMID- 3\nAID - 10.1234/a [pii]")
    assert [row.pmid for row in result.rows] == ["1", "3"]
    assert result.rows[1].doi is None
    assert result.unreadable[0].row == 4


@pytest.mark.parametrize("delimiter", [",", "\t", ";"])
def test_quoted_columns_multiline_raw_and_physical_lines(delimiter):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=delimiter)
    headers = [
        " Article TITLE ",
        "abstract_text",
        "DOI",
        "PubMed ID",
        "Publication Year",
        "Journal Name",
        "Author(s)",
        "notes",
    ]
    values = [
        f"Trial{delimiter} one",
        'Line "1"\r\nLine 2',
        "10.1234/ABC",
        "1",
        "2021",
        "Journal",
        "One, A; Two, B",
        "私の注記",
    ]
    writer.writerows([headers, values, ["wrong"], [""] * len(headers), values])
    result = parse(stream.getvalue().encode())
    assert [row.row for row in result.rows] == [2, 6]
    assert [issue.row for issue in result.unreadable] == [4, 5]
    row = result.rows[0]
    assert row.format == ("tsv" if delimiter == "\t" else "csv")
    assert json.loads(row.raw) == dict(zip(headers, values, strict=True))
    assert (row.title, row.abstract) == tuple(values[:2])
    assert (row.doi, row.pmid, row.year, row.journal) == (
        "10.1234/abc",
        "1",
        "2021",
        "Journal",
    )
    assert row.authors == ("One, A", "Two, B")


@pytest.mark.parametrize("broken", ['"unfinished,x', '"bad"illegal,x', "missing", ","])
def test_damaged_csv_recovers_following_rows(broken):
    result = parse(f"title,abstract\nFirst,A\n{broken}\nLast,B".encode(), "items.csv")
    assert [row.title for row in result.rows] == ["First", "Last"]
    assert len(result.unreadable) == 1
    assert result.unreadable[0].row == 3 and result.unreadable[0].reason


def test_no_readable_records():
    result = parse(b"pmid,doi\n123456789,10.1234/\ninvalid,\n")
    assert not result.rows
    assert [issue.row for issue in result.unreadable] == [2, 3]


def test_bad_cells_and_repeated_csv_errors_have_absolute_line_numbers():
    result = parse(
        b'title,abstract\n"bad"x,a\nTitle,Text\n"bad"y,b\nbroken,\x00\nLast,OK'
    )
    assert [row.row for row in result.rows] == [3, 6]
    assert [issue.row for issue in result.unreadable] == [2, 4, 5]


def test_duplicate_headers_cannot_silently_overwrite_fields():
    result = parse(b"title,title\nFirst,Second")
    assert not result.rows
    assert result.unreadable[0].row == 1


def test_broken_encoding_keeps_utf8_neighbors_without_bom():
    content = "title\n日本語\n".encode() + b"\x81\n" + "研究".encode()
    result = parse(content)
    assert [row.title for row in result.rows] == ["日本語", "研究"]
    assert [issue.row for issue in result.unreadable] == [3]
