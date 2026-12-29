"""Purpose: Guard identifier, markup and RIS field boundaries during import.
Inputs: Synthetic records with ambiguous fields and punctuation.
Outputs: Assertions about identity, duplicate grouping and exported fields.
Depends: pytest, parsers, deduplicate and exports.
"""

import pytest

from rct_filter.deduplicate import deduplicate
from rct_filter.exports import export_ris
from rct_filter.parsers import parse


@pytest.mark.parametrize("tag", ["AN", "ID", "M1", "C1", "UR"])
def test_unlabelled_numbers_never_merge_unrelated_records(tag):
    content = f"TY  - JOUR\nTI  - Trial\n{tag}  - 2\nDB  - Other\nER  -\n"
    rows = parse((content * 2).encode()).rows
    assert len(deduplicate(rows)) == 2
    assert all(row.pmid is None for row in rows)


@pytest.mark.parametrize(
    "database", ["DB  - PubMed", "DP  - Ovid MEDLINE", "DB  - nlm"]
)
def test_database_qualifies_only_accession_number_in_its_own_record(database):
    rows = parse(
        f"TY  - JOUR\nAN  - 12\n{database}\nER  -\n"
        f"TY  - JOUR\nTI  - Other\nID  - 12\n{database}\nER  -\n"
        "TY  - JOUR\nTI  - Last\nAN  - 12\nER  -".encode()
    ).rows
    assert [row.pmid for row in rows] == ["12", None, None]


def test_first_source_of_each_tag_wins_with_all_repetitions():
    rows = parse(
        b"TY  - JOUR\nTI  - Trial\nAB  - Text\nDO  - 10.1234/A\nER  -\n"
        b"TY  - JOUR\nTI  - TRIAL\nAB  - TEXT.\nDO  - 10.1234/a\nAU  - A\nAU  - B\nER  -\n"
        b"TY  - JOUR\nDO  - 10.1234/a\nAU  - C\nER  -"
    ).rows
    output = export_ris(deduplicate(rows), {}, "model")
    assert output.startswith("TY  - JOUR\nTI  - Trial\nAB  - Text\nDO  - 10.1234/A\n")
    assert all(output.count(tag + "  -") == 1 for tag in ("TI", "AB", "DO"))
    assert parse(output.encode()).rows[0].authors == ("A", "B")


@pytest.mark.parametrize("prefix", ["CI -", "CI   -", "CI\t-", "ci  -", "1A  -"])
def test_only_exact_ris_tags_end_abstract(prefix):
    (row,) = parse(f"TY  - JOUR\nAB  - Effect\n{prefix} 0.5\nER  -".encode()).rows
    assert row.abstract == f"Effect {prefix} 0.5"


def test_normalized_titles_merge_without_rewriting_text():
    title = "<i>Ａ</i> &amp; B<sup>2</sup> &#945;"
    rows = parse(f"title,pmid\n{title},12\na b² Α!,12".encode()).rows
    (record,) = deduplicate(rows)
    assert record.title == title and record.hold_reason == "no_abstract"


@pytest.mark.parametrize(
    "identifier",
    [
        "10.1002/(SICI)1097-0258(19980815/30)17:15/16<1661::AID-SIM968>3.0.CO;2-2",
        "10.1234/A,B",
        "doi: 10.1234/title;abstract",
    ],
)
def test_whole_doi_takes_precedence_over_separator(identifier):
    result = parse(identifier.encode())
    assert not result.unreadable
    (row,) = result.rows
    assert row.doi == identifier.removeprefix("doi: ").lower()


def test_empty_final_header_still_uses_semicolon():
    (row,) = parse(b"title;\nStudy;note").rows
    assert row.title == "Study"
