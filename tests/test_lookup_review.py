"""Purpose: Check batching, interpretation, progress and read retry boundaries.
Inputs: Synthetic identifiers, service replies and virtual time.
Outputs: Assertions for safe matches, partial results and bounded request counts.
Depends: pytest, test_lookup fixtures and engine modules.
"""

import json
from urllib.parse import parse_qs, unquote

import pytest
from test_lookup import Script, article, query, search, xml

from rct_filter.deduplicate import deduplicate
from rct_filter.identifiers import normalize_doi
from rct_filter.lookup import RateLimiter, lookup
from rct_filter.parsers import parse
from rct_filter.records import SourceRow
from rct_filter.transport import BeforeSend, Response


def works(*items):
    return Response(200, json.dumps({"message": {"items": items}}).encode())


def test_sections_follow_validation_text():
    content = article(doi="", abstract="A   <b>word</b></AbstractText><AbstractText>B")
    labeled = content.replace("<AbstractText>", '<AbstractText Label="Methods">', 1)
    result = Script(xml(labeled)).run(b"7")
    assert result.records[0].abstract == "Methods: A word B"


@pytest.mark.parametrize(
    "failure", [BeforeSend(), OSError(), Response(429, retry_after="7"), Response(503)]
)
def test_retry_reads_three_times_and_recover(failure):
    script = Script(failure, failure, failure, xml(article(doi="")))
    result = script.run(b"7")
    assert result.records[0].abstract == "Text"
    assert len(script.requests) == 4
    if isinstance(failure, Response) and failure.status == 429:
        assert script.times == [0, 7, 14, 21]
    assert result.unavailable == {"pubmed": frozenset(), "crossref": frozenset()}


def test_exhaustion_is_distinct_from_missing_abstract():
    script = Script(*([Response(500)] * 4), works({"DOI": "10.1234/a"}))
    result = script.run(b"pmid,doi\n7,10.1234/a\n8,")
    assert len(script.requests) == 5
    assert result.unavailable == {"pubmed": frozenset({1, 2}), "crossref": frozenset()}
    assert all(item.hold_reason == "no_abstract" for item in result.records)
    assert not Script(xml(article(abstract="", doi=""))).run(b"7").unavailable["pubmed"]


def test_doi_search_joins_by_returned_doi_only():
    script = Script(
        search("1", "2", "3", "4"),
        xml(
            article("4", "10.1234/z"),
            article("3", "10.1234/b"),
            article("2"),
            article("1"),
        ),
        works(
            {"DOI": "10.1234/c", "abstract": "Third"},
            {"DOI": "10.1234/a", "abstract": "First"},
        ),
    )
    result = script.run(b"10.1234/a\n10.1234/b\n10.1234/c")
    assert [(item.pmid, item.abstract) for item in result.records] == [
        (None, "First"),
        ("3", "Text"),
        (None, "Third"),
    ]
    first, _, third = script.requests
    assert query(first)["term"] == [
        '"10.1234/a"[doi] OR "10.1234/b"[doi] OR "10.1234/c"[doi]'
    ]
    assert query(third) == {
        "filter": ["doi:10.1234/a,doi:10.1234/b,doi:10.1234/c"],
        "rows": ["3"],
    }
    assert all(
        item.headers["User-Agent"] == "rct-filter/0.1.0" for item in script.requests
    )


def test_comma_only_single_work_and_separate_limits():
    script = Script(search(), works(), Response(404), Response(404))
    script.run(b"10.1234/a\n10.1234/b,c\n10.1234/d,e")
    assert script.times == [0, 0, 1, 2]
    assert query(script.requests[1]) == {"filter": ["doi:10.1234/a"], "rows": ["1"]}
    assert [unquote(item.path) for item in script.requests[2:]] == [
        "/works/10.1234/b,c",
        "/works/10.1234/d,e",
    ]


def test_three_thousand_records_and_long_queries():
    identifiers = [f"10.1234/{number:06d}-long-suffix" for number in range(3000)]
    script = Script(*([search()] * 60), *([works()] * 60))
    script.run("\n".join(identifiers).encode())
    assert len(script.requests) == 120 and script.now < 180
    for request in script.requests[:60]:
        assert request.body and "?" not in request.path
        assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
        assert len(parse_qs(request.body.decode())["term"][0].split(" OR ")) == 50
    for request in script.requests[60:]:
        assert query(request)["rows"] == ["50"] and request.body is None


def test_progress_and_cancellation_between_batches():
    records = deduplicate(
        SourceRow(number, "csv", pmid=str(number)) for number in range(1, 402)
    )
    script = Script(xml(), xml(), xml())
    updates = []
    result = lookup(
        records,
        script,
        limiter=RateLimiter(lambda: script.now, script.advance),
        progress=lambda done, total: updates.append((done, total)),
        cancelled=lambda: bool(script.requests),
    )
    assert len(script.requests) == 1 and len(result.records) == 401
    assert updates[-1] == (200, 401)
    updates.clear()
    lookup(records[:2], script, progress=lambda *args: updates.append(args))
    assert updates[-1] == (2, 2)


@pytest.mark.parametrize(
    "first,second,match",
    [
        ("a" * 20, "a" * 20 + ": long subtitle", True),
        ("a" * 19, "a" * 19 + ": long subtitle", False),
        ("randomized", "randomised", True),
        ("randomize", "randomise", True),
        ("randomize", "randomixe", False),
    ],
)
def test_same_title_rule_in_both_passes(first, second, match):
    rows = [
        SourceRow(i, "csv", title=title, pmid="7")
        for i, title in enumerate([first, second], 1)
    ]
    assert len(deduplicate(rows)) == (1 if match else 2)
    result = Script(xml(article(doi="", title=second))).run(
        f"pmid,title\n7,{first}".encode()
    )
    assert (result.records[0].hold_reason is None) == match


def test_multiple_doi_prefixes_are_separate_identifiers():
    line = "10.1234/a,10.1234/b"
    assert normalize_doi(line) is None
    assert [row.doi for row in parse(line.encode()).rows] == line.split(",")


def test_full_three_thousand_matching_identifiers():
    identifiers = [f"10.1234/{number}" for number in range(1, 3001)]
    searches = [
        search(*map(str, range(start, start + 50))) for start in range(1, 3001, 50)
    ]
    fetches = [
        xml(
            *(
                article(str(number), f"10.1234/{number}")
                for number in range(start, start + 200)
            )
        )
        for start in range(1, 3001, 200)
    ]
    replies = [
        works(*({"DOI": doi} for doi in identifiers[start : start + 50]))
        for start in range(0, 3000, 50)
    ]
    script = Script(*searches, *fetches, *replies)
    result = script.run("\n".join(identifiers).encode())
    assert len(script.requests) == 135 and script.now < 180
    assert [item.pmid for item in result.records] == list(map(str, range(1, 3001)))
    assert not any(result.unavailable.values())


def test_empty_progress_and_cancelled_before_lookup():
    updates = []
    script = Script()
    lookup((), script, progress=lambda *args: updates.append(args))
    assert updates == [(0, 0)]
    records = deduplicate(parse(b"10.1234/a\n7").rows)
    result = lookup(records, script, cancelled=lambda: True)
    assert not script.requests and result.records == records


def test_an_answer_without_the_record_is_not_a_failed_request():
    script = Script(xml(), works())
    result = script.run(b"pmid,doi\n7,10.1234/a")
    assert not any(result.unavailable.values())
    assert result.notices[1].status == "not_checked"
