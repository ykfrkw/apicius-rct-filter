"""Purpose: Keep slow or growing files from holding up everyone else's imports.
Inputs: Synthetic files made of broken quotes, endless lines and repeated words.
Outputs: Assertions about refusals, bounded work and unchanged ordinary results.
Depends: pytest, engine parsers, limits, comparison and deduplicate.
"""

import time

import pytest

from rct_filter import parsers
from rct_filter.comparison import Effort, real_abstract, titles_match
from rct_filter.deduplicate import deduplicate
from rct_filter.identifiers import normalize_doi, normalize_pmid
from rct_filter.limits import Limits, TooDamaged, TooLarge, TooManyRows
from rct_filter.parsers import parse, tabular
from rct_filter.records import SourceRow


@pytest.mark.parametrize(
    "content",
    [
        b"12345678\n" * 1000,
        b"12345678 " * 1000,
        b"title,pmid\n" + b"A,1\n" * 1000,
        b"title,pmid\n" + b"A\n" * 1000,
        b"TY  - JOUR\nAN  - PMID 5\nER  -\n" * 1000,
        b"PMID- 5\n\n" * 1000,
        b"word\n" * 1000,
    ],
)
def test_reading_stops_at_the_row_limit(content, monkeypatch):
    made = []
    original = parsers._read

    def counted(*arguments):
        for item in original(*arguments):
            made.append(item)
            yield item

    monkeypatch.setattr(parsers, "_read", counted)
    with pytest.raises(TooManyRows):
        parse(content, limits=Limits(rows=10))
    assert len(made) <= 11
    monkeypatch.undo()
    result = parse(content, limits=Limits(rows=1001))
    assert result == parse(content)


def test_broken_quotes_are_not_read_again_and_again(monkeypatch):
    read = []
    original = tabular._Source.__next__

    def counted(source):
        read.append(1)
        return original(source)

    monkeypatch.setattr(tabular._Source, "__next__", counted)
    content = b"title,abstract\n" + b'",x","\n' * 2000
    with pytest.raises(TooDamaged) as caught:
        parse(content, limits=Limits(steps=10_000))
    assert len(read) < 20_000
    # The person still learns which lines are broken.
    assert caught.value.unreadable[0].row == 2


@pytest.mark.parametrize(
    "content, limits",
    [
        (b"\n" * 101, Limits(lines=100)),
        ("a\n".encode("utf-16") * 101, Limits(lines=100)),
        (b"1" * 101, Limits(record=100)),
        (("1" * 101).encode("utf-16"), Limits(record=100)),
        (b"TY  - JOUR\nTI  - A\n" + b"more\n" * 30 + b"ER  -\n", Limits(record=100)),
        (b"title," + b"long name," * 50 + b"\n" + b"A\n", Limits(kept=500)),
        ("title,abstract\nA,\U0001f600".encode() + b"a" * 200, Limits(kept=1000)),
        (b"title,authors\nA," + b"ab;" * 100, Limits(kept=5000)),
    ],
)
def test_large_content_is_refused(content, limits):
    with pytest.raises(TooLarge):
        parse(content, limits=limits)
    parse(content)


def test_one_row_cannot_span_the_whole_file():
    content = b"title,abstract\n" + b'a,"\n",' * 100
    with pytest.raises(TooDamaged):
        parse(content, limits=Limits(record=200))


def test_numbers_in_prose_and_headers_cost_steps():
    for content in (b"some words " + b"1. " * 100, b"no,header," * 100):
        with pytest.raises(TooDamaged):
            parse(content, limits=Limits(steps=50))


def test_long_blanks_do_not_multiply_the_time():
    blanks = " " * 3000
    start = time.perf_counter()
    for _ in range(300):
        assert normalize_pmid(f"PMID{blanks}x") is None
        assert normalize_pmid(f"pubmed{blanks}x") is None
        assert normalize_doi("10.1234/" + ")" * 5000) is None
    content = f"PMID- 1\nLID - x{blanks * 10}x\n".encode() * 10
    assert parse(content).rows
    # Unbounded backtracking takes minutes here.
    assert time.perf_counter() - start < 5
    assert normalize_pmid(f"PMID{blanks}: 12") == "12"
    assert normalize_pmid("PubMed ID : 12") == "12"


def test_repeated_words_cannot_use_more_than_the_effort():
    first, second = "ab " * 600 + "abcde", "ab " * 600 + "abcdf"
    effort = Effort(remaining=10)
    assert titles_match(first, second, Effort())
    assert not titles_match(first, second, effort)
    assert effort.remaining < 0
    tagged = "<a>" * 100 + "Sleep trial of adults"
    assert titles_match(tagged, "Sleep trial of adults", Effort())
    assert not titles_match(tagged, "Sleep trial of adults", Effort(remaining=10))


def test_a_file_of_such_pairs_ends_soon_and_keeps_every_reference():
    rows = []
    for number in range(0, 6000, 2):
        for ending in ("abcde", "abcdf"):
            title = "ab " * 600 + ending
            rows.append(SourceRow(len(rows) + 1, "csv", title, doi=f"10.1000/{number}"))
    start = time.perf_counter()
    records = deduplicate(rows)
    assert time.perf_counter() - start < 25
    assert sum(len(record.rows) for record in records) == len(rows)
    assert records[-1].hold_reason == "conflicting_details"


def test_long_text_is_an_abstract_without_comparing_it():
    assert real_abstract("<p>No abstract available</p>") is None
    assert real_abstract("\ufdfa" * 3000)
    assert real_abstract("<a>" * 500)


@pytest.mark.parametrize(
    "limits, error",
    [(Limits(rows=3), TooManyRows), (Limits(lines=5), TooLarge)],
)
def test_files_read_with_the_same_limits_share_them(limits, error):
    content = b"title,abstract\nA,Text\nB,Text\n"
    assert parse(content, limits=limits).lines == 3
    with pytest.raises(error):
        parse(content, limits=limits)
