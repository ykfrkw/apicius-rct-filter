"""Purpose: Verify private, bounded resolution and source-preserving enrichment.
Inputs: Synthetic PubMed and Crossref replies and a simulated clock.
Outputs: Routing, grouping, provenance, rate and incomplete-check assertions.
Depends: pytest, lookup, parsers, records, transport and deduplicate.
"""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from rct_filter.deduplicate import deduplicate
from rct_filter.lookup import RateLimiter, lookup
from rct_filter.parsers import parse
from rct_filter.records import UniqueRecord
from rct_filter.transport import BeforeSend, Response


def article(pmid="7", doi="10.1234/a", title="Trial", abstract="Text", links=""):
    return f"""<PubmedArticle><MedlineCitation><PMID>{pmid}</PMID>
    <Article><ArticleTitle>{title}</ArticleTitle>
    <Abstract><AbstractText>{abstract}</AbstractText></Abstract></Article>
    {links}</MedlineCitation><PubmedData><ArticleIdList>
    <ArticleId IdType="doi">{doi}</ArticleId></ArticleIdList></PubmedData></PubmedArticle>"""


def xml(*articles):
    return Response(
        200, ("<PubmedArticleSet>" + "".join(articles) + "</PubmedArticleSet>").encode()
    )


def work(**fields):
    return Response(
        200,
        json.dumps({"message": {"items": [{"DOI": "10.1234/a", **fields}]}}).encode(),
    )


def search(*identifiers):
    return Response(
        200,
        json.dumps(
            {"esearchresult": {"idlist": identifiers, "count": str(len(identifiers))}}
        ).encode(),
    )


class Script:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []
        self.times = []
        self.now = 0.0

    def advance(self, duration):
        self.now += duration

    def send(self, request):
        self.requests.append(request)
        self.times.append(self.now)
        reply = next(self.responses)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def run(self, content, key=None):
        limiter = RateLimiter(lambda: self.now, self.advance)
        return lookup(
            deduplicate(parse(content).rows), self, limiter=limiter, ncbi_key=key
        )


def query(request):
    return parse_qs(
        request.body.decode() if request.body else urlsplit(request.path).query
    )


def test_doi_search_and_regroup_prefer_later_input_preserve_all_sources():
    script = Script(
        search("7"), xml(article(title="Tr<i>ial</i>", abstract="My abstract"))
    )
    result = script.run(
        b"title,abstract,doi,pmid\n,,10.1234/a,\nTRIAL!, My abstract ,,7"
    )
    (record,) = result.records
    assert record.hold_reason is None and (record.id, record.pmid) == (1, "7")
    assert [row.row for row in record.rows] == [2, 3]
    assert record.rows[0].title is None
    assert (record.title, record.abstract) == ("TRIAL!", " My abstract ")
    assert record.provenance == {"title": 3, "abstract": 3, "doi": 2, "pmid": 3}
    assert set(result.provenance[1].values()) == {"input"}
    first, second = script.requests
    assert query(first)["term"] == ['"10.1234/a"[doi]']
    assert query(second)["id"] == ["7"]
    assert result.notices[1].unchecked == ("crossref",)
    assert not result.unavailable["crossref"]
    assert all(
        request.body is None and "TRIAL" not in request.path
        for request in script.requests
    )


def test_pubmed_nested_text_and_retraction_without_asking_crossref():
    script = Script(
        xml(
            article(
                title="Trial <i>A</i>",
                abstract="First <b>word</b></AbstractText><AbstractText>Second",
                links='<CommentsCorrections RefType="RetractionIn"/>',
            )
        )
    )
    result = script.run(b"7")
    (record,) = result.records
    assert (record.title, record.abstract, record.doi) == (
        "Trial A",
        "First word Second",
        "10.1234/a",
    )
    assert result.provenance[1] == {
        "pmid": "input",
        "doi": "pubmed",
        "title": "pubmed",
        "abstract": "pubmed",
    }
    assert result.notices[1].status == "retracted"
    assert result.notices[1].unchecked == ("crossref",)
    assert not result.unavailable["crossref"]
    assert len(script.requests) == 1 and "efetch" in script.requests[0].path


@pytest.mark.parametrize("is_known", [False, True])
def test_crossref_is_asked_only_for_what_pubmed_lacks(is_known):
    complete = b"title,abstract,pmid,doi\nTrial,Text,7,10.1234/a"
    pubmed = xml(article()) if is_known else xml()
    updates = []
    script = Script(pubmed, work(**{"updated-by": [{"type": "retraction"}]}))
    result = lookup(
        deduplicate(parse(complete).rows),
        script,
        limiter=RateLimiter(lambda: script.now, script.advance),
        progress=lambda *counts: updates.append(counts),
    )
    assert len(script.requests) == (1 if is_known else 2)
    assert result.notices[1].status == ("none_found" if is_known else "retracted")
    assert updates[-1] == (1, 1)


@pytest.mark.parametrize(
    "found", [article(title="Unrelated"), article(doi="10.1234/other")]
)
def test_an_article_that_does_not_match_does_not_replace_crossref(found):
    script = Script(xml(found), work(**{"updated-by": [{"type": "retraction"}]}))
    result = script.run(b"title,pmid,doi\nTrial,7,10.1234/a")
    assert len(script.requests) == 2
    assert result.records[0].hold_reason == "conflicting_details"
    assert result.notices[1].status == "retracted"


def test_crossref_outage_for_a_record_without_an_abstract():
    script = Script(xml(article(abstract="")), *[BeforeSend() for _ in range(4)])
    result = script.run(b"7")
    assert result.unavailable["crossref"] == frozenset({1})
    assert len(script.requests) == 5


@pytest.mark.parametrize(
    "replies",
    [
        (search(),),
        (search("7", "8"), xml(article(), article("8"))),
        (Response(200, b"{}"),),
        (TimeoutError(),) * 4,
    ],
)
def test_no_unique_search_match_falls_back_to_crossref(replies):
    script = Script(
        *replies,
        work(
            title=["Trial"],
            abstract="<jats:p>A &amp; <i>B</i></jats:p><jats:p>C</jats:p>",
            **{"updated-by": [{"type": "correction"}]},
        ),
    )
    result = script.run(b"10.1234/a")
    (record,) = result.records
    assert (record.title, record.abstract, record.pmid) == ("Trial", "A & B C", None)
    assert result.provenance[1]["abstract"] == "crossref"
    assert result.notices[1].unchecked == ("pubmed",)
    assert result.notices[1].status == "corrected"
    assert len(script.requests) == len(replies) + 1


@pytest.mark.parametrize(
    "pubmed, crossref",
    [
        (article(title="Different"), work()),
        (article(abstract=""), work(title=["Different"])),
        (article(doi="10.1234/b"), work()),
    ],
)
def test_conflict_holds_without_partial_changes(pubmed, crossref):
    result = Script(xml(pubmed), crossref).run(b"title,pmid,doi\nTrial,7,10.1234/a")
    (record,) = result.records
    assert record.hold_reason == "conflicting_details"
    assert record.title == "Trial" and record.abstract is None


def test_no_identifier_no_request_and_empty_input():
    script = Script()
    assert not script.run(b"").records
    result = script.run(b"title,abstract\nTrial,A")
    assert not script.requests and result.notices[1].status == "not_checked"


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"<broken",
        b"\x00",
        b'<!DOCTYPE r [<!ENTITY external SYSTEM "urn:unavailable">]><r>&external;</r>',
        b'<!DOCTYPE r [<!ENTITY inner "X">]><r>&inner;</r>',
    ],
)
def test_broken_or_unsafe_xml_and_invalid_crossref(content):
    script = Script(Response(200, content), Response(200, b"null"))
    result = script.run(b"pmid,doi\n7,10.1234/a")
    assert result.records[0].hold_reason == "no_abstract"
    assert result.notices[1].status == "not_checked"
    assert result.notices[1].unchecked == ("pubmed", "crossref")


def test_batches_of_two_hundred_and_no_cross_association():
    script = Script(xml(article("2", doi=""), article("201", doi="")), xml())
    result = script.run("\n".join(map(str, range(1, 202))).encode())
    assert [len(query(request)["id"][0].split(",")) for request in script.requests] == [
        200,
        1,
    ]
    assert result.records[1].title == "Trial"
    assert result.records[200].title is None


@pytest.mark.parametrize("key, rate", [(None, 3), ("synthetic", 10)])
def test_rate_limit_and_key_isolation(key, rate):
    script = Script(*([Response(404)] * 24))
    script.run("\n".join(f"10.1234/{index}" for index in range(600)).encode(), key)
    assert script.times[:12] == [index // rate for index in range(12)]
    assert script.times[12:] == [11 // rate + index for index in range(12)]
    for request in script.requests:
        assert "synthetic" not in repr(request)
        assert ("api_key" in query(request)) == bool(key and "ncbi" in request.host)


def test_second_grouping_isolates_new_conflicts():
    script = Script(xml(article("7"), article("8")), work())
    result = script.run(b"7 8")
    assert [item.hold_reason for item in result.records] == ["conflicting_details"] * 2
    assert [item.id for item in result.records] == [1, 2]
    assert all(isinstance(item, UniqueRecord) for item in result.records)
