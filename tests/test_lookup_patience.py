"""Purpose: Verify that a lookup stops asking a service that only fails, and only then.
Inputs: Scripted failures and slow answers on a simulated clock.
Outputs: Assertions on the requests sent, the time passed and what counts as unavailable.
Depends: pytest, lookup, patience and test_lookup fixtures.
"""

import pytest
from test_lookup import article, search, work, xml

from rct_filter.lookup import RateLimiter, lookup
from rct_filter.lookup.patience import Patience
from rct_filter.records import UniqueRecord
from rct_filter.transport import BeforeSend, Response


class Timed:
    """Each request takes the given seconds, and then gives the next reply."""

    def __init__(self, reply, seconds=0.0):
        self.reply = reply
        self.seconds = seconds
        self.sent = []
        self.now = 0.0

    def advance(self, duration):
        self.now += duration

    def send(self, request):
        self.sent.append(request)
        self.advance(self.seconds)
        reply = self.reply(request)
        if isinstance(reply, Exception):
            raise reply
        return reply


def run(script, records, patience):
    limiter = RateLimiter(lambda: script.now, script.advance)
    return lookup(records, script, limiter=limiter, patience=patience)


def references(count, **fields):
    return [
        UniqueRecord(number, (), f"Trial {number}", None, pmid=str(number), **fields)
        for number in range(1, count + 1)
    ]


@pytest.mark.parametrize(
    ("reply", "seconds", "longest"),
    [
        (BeforeSend(), 0, 60),
        (Response(500), 0, 60),
        (Response(429), 0, 60),
        (Response(429, retry_after="3600"), 0, 1),
        # A silent service costs its full timeout once.
        (TimeoutError(), 60, 61),
    ],
)
def test_a_service_that_only_fails_is_given_up_in_time(reply, seconds, longest):
    script = Timed(lambda request: reply, seconds)
    patience = Patience()
    result = run(script, references(2000), patience)
    assert script.now <= longest and patience.is_spent("pubmed")
    assert len(result.unavailable["pubmed"]) == 2000
    assert not patience.allows_repeat(10)


def test_a_slow_service_that_answers_is_never_cut_off():
    script = Timed(lambda request: xml(), 55)
    patience = Patience()
    result = run(script, references(1000), patience)
    assert len(script.sent) == 5 and script.now >= 275
    assert result.unavailable["pubmed"] == frozenset() and patience.failed == {}


def test_answers_between_failures_start_the_count_anew():
    replies = [Response(500), Response(500), Response(500), xml()] * 10
    script = Timed(lambda request: replies.pop(0), 10)
    result = run(script, references(2000), Patience())
    assert len(script.sent) == 40 and result.unavailable["pubmed"] == frozenset()


def test_one_service_out_does_not_stop_the_other():
    def reply(request):
        if request.host == "api.crossref.org":
            return work(title=["Trial 1"], abstract="Text")
        return Response(500) if "efetch" in request.path else search()

    records = [UniqueRecord(1, (), "Trial 1", None, doi="10.1234/a", pmid="1")]
    script = Timed(reply, 30)
    patience = Patience()
    result = run(script, records, patience)
    assert result.records[0].abstract == "Text"
    assert result.unavailable == {"pubmed": {1}, "crossref": frozenset()}


def test_repeats_end_when_the_waits_and_failures_add_up():
    patience = Patience()
    patience.lose("pubmed", 28)
    patience.lose("crossref", 28)
    assert patience.allows_repeat(10)
    assert not patience.allows_repeat(40)
    patience.answered("crossref")
    assert patience.allows_repeat(40)


def test_without_patience_every_group_gets_all_attempts():
    script = Timed(lambda request: Response(500))
    run(script, references(1200), None)
    assert len(script.sent) == 24


def test_an_article_is_still_found_after_a_refusal():
    replies = [Response(429, retry_after="5"), xml(article())]
    script = Timed(lambda request: replies.pop(0) if replies else work())
    result = run(script, [UniqueRecord(1, (), "Trial", None, pmid="7")], Patience())
    assert result.records[0].abstract == "Text" and script.now >= 5
