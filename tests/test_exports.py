"""Purpose: Verify lossless bibliographic fields and safe score exports.
Inputs: Original RIS, other reference formats and hostile field contents.
Outputs: Assertions on parsed exports, exact scores and record boundaries.
Depends: pytest, engine modules and Python standard library.
"""

import csv
import io
import json
from dataclasses import replace

import pytest

from rct_filter.deduplicate import deduplicate
from rct_filter.exports import export_csv, export_ris
from rct_filter.parsers import parse
from rct_filter.records import SourceRow


def test_ris_round_trip_preserves_all_tags_repetition_and_notes():
    fields = (
        "TY  - CONF\nT1  - A title\nAU  - A\nAU  - B\nAU  - B\n"
        "N2  - A long\n      abstract\nN1  - Old note\nN1  - Another\n"
        "KW  - Trials\nC9  - Local value\nUR  - https://example.org/\n"
        "DO  - 10.1234/ABC\n"
    )
    original = parse((fields + "ER  -\n").encode()).rows
    score = 0.11999999999999998
    exported = export_ris(deduplicate(original), {1: score}, "version")
    note = f"N1  - APICIUS RCT Filter score: {score}; model: version\n"
    assert exported == fields + note + "ER  -\n"
    result = parse(exported.encode())
    assert not result.unreadable
    (row,) = result.rows
    assert replace(row, raw=original[0].raw) == original[0]
    assert row.raw.startswith(fields)


@pytest.mark.parametrize("product", ["RCT Filter", "APICIUS RCT Filter"])
def test_files_exported_under_either_name_are_read_again(product):
    note = f"N1  - {product} score: 0.3; model: version"
    content = f"TY  - JOUR\nTI  - Title\nAB  - Text\n{note}\nER  -\n"
    result = parse(content.encode())
    (row,) = result.rows
    assert not result.unreadable and (row.title, row.abstract) == ("Title", "Text")
    exported = export_ris(deduplicate(result.rows), {1: 0.4}, "version")
    assert note in exported and "APICIUS RCT Filter score: 0.4" in exported


def test_ris_merged_sources_retain_first_notes_and_fill_missing_fields():
    references = parse(
        b"TY  - JOUR\nAN  - PMID: 1\nN1  - First\nER  -\n"
        b"TY  - JOUR\nAN  - PMID: 1\nTI  - Title\nAB  - Text\nN1  - Second\nER  -"
    ).rows
    output = export_ris(deduplicate(references), {1: 0}, "model")
    assert "N1  - First" in output and "N1  - Second" not in output
    assert output.count("AN  - PMID: 1") == 1
    (row,) = parse(output.encode()).rows
    assert (row.title, row.abstract) == ("Title", "Text")


def test_synthesized_ris_from_nbib_and_identifiers():
    references = (
        parse(
            b"PMID- 1\nTI  - Trial\nAB  - Review\nDP  - 2024\nAU  - One\nAU  - Two\n"
            b"JT  - Journal\nAID - 10.1234/Article [doi]\n"
        ).rows
        + parse(b"2 10.1234/Other").rows
    )
    output = export_ris(deduplicate(references), {1: 0.1}, "model")
    first, second, third = parse(output.encode()).rows
    assert (first.title, first.abstract, first.journal) == (
        "Trial",
        "Review",
        "Journal",
    )
    assert (first.year, first.authors) == ("2024", ("One", "Two"))
    assert (first.pmid, first.doi) == ("1", "10.1234/article")
    assert second.pmid == "2" and third.doi == "10.1234/other"
    assert output.count("APICIUS RCT Filter held: no_abstract") == 2
    assert output.count("APICIUS RCT Filter score:") == 1


def test_no_ris_field_or_record_injection():
    rows = parse(
        b'title,abstract,authors,journal\n"Title\r\nTY  - BOOK","A\nER  -",'
        b'"Author\rAU  - Extra","Journal\nN1  - Injected"'
    ).rows
    output = export_ris(deduplicate(rows), {1: 0.1}, "model\r\nAB  - Changed")
    assert [line[:2] for line in output.splitlines() if line] == [
        "TY",
        "TI",
        "AB",
        "JO",
        "AU",
        "N1",
        "ER",
    ]
    (row,) = parse(output.encode()).rows
    assert row.abstract == "A ER  -"


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r", "  =", "\n+"])
def test_csv_formula_prefixes_are_escaped_in_every_column(prefix):
    value = prefix + "formula"
    records = deduplicate([SourceRow(1, "csv", value, value, value, value, (value,))])
    output = export_csv(records, {1: 0}, value)
    (row,) = csv.DictReader(io.StringIO(output.removeprefix("\ufeff"), newline=""))
    for field in ("title", "abstract", "year", "journal", "authors", "model"):
        assert row[field] == "'" + value
    assert row["score"] == "0"


def test_csv_exact_score_and_source_trace():
    references = parse(
        b'title,abstract,pmid,note\n"One, first","Text\nline",1,original\n'
        b",,1,second\nTwo,,2,held\n"
    ).rows
    score = 0.12345678901234568
    exported = export_csv(deduplicate(references), {1: score}, "model")
    first, second = csv.DictReader(
        io.StringIO(exported.removeprefix("\ufeff"), newline="")
    )
    assert first["title"] == "One, first" and first["abstract"] == "Text\nline"
    assert first["score"] == str(score) and first["model"] == "model"
    assert first["source_rows"] == "2;4"
    assert [json.loads(source)["note"] for source in json.loads(first["raw"])] == [
        "original",
        "second",
    ]
    assert second["score"] == "" and second["hold_reason"] == "no_abstract"


def test_empty_exports():
    assert export_ris([], {}, "") == ""
    output = export_csv([], {}, "")
    assert output.startswith("\ufeffid,title,")
    assert not list(csv.DictReader(io.StringIO(output)))


def test_held_export_never_reports_a_stale_score():
    records = deduplicate(parse(b"1").rows)
    output = export_ris(records, {1: 0}, "model")
    assert "APICIUS RCT Filter held: no_abstract" in output and "score:" not in output
    (row,) = csv.DictReader(io.StringIO(export_csv(records, {1: 0}, "model")))
    assert row["score"] == "" and row["hold_reason"] == "no_abstract"
