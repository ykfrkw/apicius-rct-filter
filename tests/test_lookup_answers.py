"""Purpose: Check that an interrupted lookup resumes from the answers it saved.
Inputs: Synthetic identifiers, scripted replies and an in-memory store.
Outputs: Assertions about repeated requests, equal results and left out DOIs.
Depends: pytest, test_lookup fixtures and engine modules.
"""

import json

import pytest
from test_lookup import Script, article, search, xml
from test_lookup_review import works

from rct_filter.deduplicate import deduplicate
from rct_filter.lookup import RateLimiter, lookup
from rct_filter.parsers import parse
from rct_filter.transport import Response


class Store:
    def __init__(self):
        self.saved = {}
        self.failures = set()

    def load(self, question):
        return self.saved.get(question)

    def save(self, question, answer, *, is_failure):
        assert question not in self.saved
        self.saved[question] = answer
        if is_failure:
            self.failures.add(question)


class Interrupted(Exception):
    pass


CONTENT = b"doi,pmid,title\n10.1234/a,,\n10.1234/b,,\n,7,\n10.1234/c;d,,\n"


def replies():
    return (
        search("1"),
        xml(article("1", "10.1234/a"), article("7", "10.1234/z")),
        works({"DOI": "10.1234/b", "title": ["B"], "abstract": "Second"}),
    )


def run(script, **options):
    return lookup(
        deduplicate(parse(CONTENT).rows),
        script,
        limiter=RateLimiter(lambda: script.now, script.advance),
        **options,
    )


def test_every_request_is_sent_once_over_many_interruptions():
    expected = run(Script(*replies()))
    store = Store()
    script = Script(*replies())
    interruptions = 0
    while True:
        sent = len(script.requests)

        def stop(sent=sent):
            if len(script.requests) > sent:
                raise Interrupted()
            return False

        try:
            result = run(script, answers=store, cancelled=stop)
            break
        except Interrupted:
            interruptions += 1
    # Nothing is left to interrupt after the last request.
    assert interruptions == 2 and len(script.requests) == 3
    assert result == expected and not store.failures


def test_a_stopped_request_is_not_saved_as_a_failure():
    store = Store()
    script = Script(*[Response(500)] * 8)
    run(script, answers=store, cancelled=lambda: bool(script.requests))
    assert not store.saved
    result = run(Script(*[Response(500)] * 12), answers=store)
    assert store.failures and result.unavailable["pubmed"]
    # A failure is not asked again until the caller forgets it.
    assert run(Script(), answers=store) == result


@pytest.mark.parametrize("maximum, asked", [(None, 3), (0, 0), (2, 2), (5, 3)])
def test_dois_that_need_their_own_request_are_limited(maximum, asked):
    content = b"10.1234/a,1\n10.1234/a,2\n10.1234/a,3\n10.1234/b"
    updates = []
    script = Script(search(), works(), *[Response(404)] * asked)
    result = lookup(
        deduplicate(parse(content).rows),
        script,
        limiter=RateLimiter(lambda: script.now, script.advance),
        max_singles=maximum,
        progress=lambda *numbers: updates.append(numbers),
    )
    assert len(script.requests) == 2 + asked
    assert result.left_out == 3 - asked
    assert len(result.unavailable["crossref"]) == 3
    assert updates[-1] == (4, 4)
    assert json.dumps(sorted(result.unavailable["crossref"])) == "[1, 2, 3]"
