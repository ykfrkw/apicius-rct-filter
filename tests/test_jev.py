"""Purpose: Verify the pinned request, secret handling and retry boundaries.
Inputs: Synthetic responses and the authoritative question fixture.
Outputs: Outcome, payload, timing and request-count assertions.
Depends: pytest, recipe, transport and jev_client.
"""

import json
from pathlib import Path

import pytest

from rct_filter import recipe
from rct_filter.jev_client import (
    Failure,
    JevClient,
    Score,
    Uncertain,
    WrongModelVersion,
)
from rct_filter.transport import BeforeSend, Response


class Script:
    def __init__(self, *replies):
        self.replies = iter(replies)
        self.requests = []

    def send(self, request):
        self.requests.append(request)
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return reply


def answer(value=0.12, tokens=15, model=recipe.MODEL):
    payload = {
        "model": model,
        "usage": {"input_tokens": tokens, "output_tokens": 1},
        "answers": {"trial": {"type": "noul", "noul": value}},
    }
    return Response(200, json.dumps(payload).encode())


@pytest.mark.parametrize("value", [0, 0.12, 1])
def test_exact_question_unmodified_text_and_usage(value):
    source = Path(__file__).parents[1] / "validation" / "data" / "prompt.json"
    question = json.loads(source.read_text())["questions"]
    title, abstract = " 日本語 \n ", "é" * 12000 + "\nEnd  "
    script = Script(answer(value))
    client = JevClient("synthetic", script)
    assert client.score(title, abstract) == Score(value, 15, "jev-1.16.0", 1)
    (request,) = script.requests
    assert json.loads(request.body) == {
        "model": "jev-1.16.0",
        "questions": question,
        "state": {"title": title, "abstract": abstract},
    }
    assert request.headers["User-Agent"] == "rct-filter/0.1.0"
    assert request.headers["Authorization"] == "Bearer synthetic"
    assert (request.host, request.path) == ("api.typesafe.ai", "/v1/systemone")
    assert recipe.RECOMMENDED_CUTOFF == 0.12 and recipe.ACCURACY is None


def test_synthetic_environment_and_secret_redaction(monkeypatch, caplog):
    monkeypatch.setattr(
        "os.getenv", lambda name: "synthetic" if name == "TYPESAFE_AI_API_KEY" else None
    )
    script = Script(OSError("synthetic"))
    client = JevClient(transport=script)
    outcome = client.score(None, "A")
    assert outcome == Uncertain()
    assert "synthetic" not in repr((client, script.requests, outcome)) + caplog.text
    with pytest.raises(ValueError) as error:
        JevClient("synthetic\r\n")
    assert "synthetic" not in repr(error.value)
    with pytest.raises(ValueError):
        JevClient("")


@pytest.mark.parametrize(
    "reply",
    [
        TimeoutError(),
        Exception("synthetic"),
        Response(0),
        ConnectionResetError(),
        Response(200),
        Response(200, b"broken"),
        Response(200, b"{}"),
        Response(200, b"[]"),
        Response(202),
        Response(200, answer().body + b" " * (1 << 20)),
        *(
            answer(value)
            for value in [None, True, -0.001, 1.01, "1", float("nan"), float("inf")]
        ),
        *(answer(tokens=value) for value in [None, True, -1, 1.1, "1"]),
        answer(model=""),
    ],
)
def test_uncertain_never_retried(reply):
    script = Script(reply, answer())
    assert JevClient("test", script).score("T", "A") == Uncertain()
    assert len(script.requests) == 1


@pytest.mark.parametrize("status", [301, 302, 307, 308, 400, 401, 402, 403, 413])
def test_redirect_or_refusal_stops_request(status):
    script = Script(Response(status), answer())
    failure = JevClient("test", script).score(None, "A")
    assert failure == Failure(status)
    assert failure.fatal == (status in {401, 402, 403})
    assert len(script.requests) == 1


def test_model_mismatch_discards_answer():
    assert JevClient("test", Script(answer(model="other"))).score(
        None, "A"
    ) == WrongModelVersion(15)


def test_retry_after_seconds_and_http_date(monkeypatch):
    monkeypatch.setattr("time.time", lambda: 0)
    script = Script(
        BeforeSend(),
        Response(429, retry_after="7"),
        Response(599, retry_after="Thu, 01 Jan 1970 00:00:09 GMT"),
        answer(),
    )
    delays = []
    assert isinstance(JevClient("test", script, delays.append).score(None, "A"), Score)
    assert delays == [2, 7, 9]
    assert len(script.requests) == 4


@pytest.mark.parametrize(
    "reply", [BeforeSend(), Response(429), Response(500), Response(529)]
)
def test_four_attempt_limit(reply):
    script = Script(*([reply] * 4), answer())
    delays = []
    assert isinstance(
        JevClient("test", script, delays.append).score(None, "A"), Failure
    )
    assert len(script.requests) == 4 and delays == [2, 4, 8]


def test_production_transport_read_limit_redirect_and_private_errors(monkeypatch):
    from unittest.mock import Mock

    from rct_filter.transport import HttpsTransport, Request

    connection = Mock()
    constructor = Mock(return_value=connection)
    monkeypatch.setattr("rct_filter.transport.HTTPSConnection", constructor)
    transport = HttpsTransport()
    request = Request("example.invalid", "/private", limit=4)
    response = connection.getresponse.return_value
    response.status = 307
    response.getheader.return_value = None
    assert transport.send(request).status == 307
    assert constructor.call_count == connection.request.call_count == 1
    response.read.assert_not_called()
    response.status = 200
    response.length = 0
    response.read.return_value = b"1234"
    assert transport.send(request).body == b"1234"
    response.read.assert_called_once_with(5)
    response.read.return_value = b"12345"
    with pytest.raises(OSError):
        transport.send(request)
    response.read.return_value = b"123"
    response.length = 1
    with pytest.raises(OSError):
        transport.send(request)
    connection.connect.side_effect = TimeoutError("synthetic")
    with pytest.raises(BeforeSend) as error:
        transport.send(request)
    assert "synthetic" not in repr(error.value)
    connection.connect.side_effect = None
    connection.request.side_effect = TimeoutError("synthetic")
    assert JevClient("test", transport).score("T", "A") == Uncertain()
    assert connection.close.call_count == 6


def test_recipe_and_reuse_digests_cover_fixed_fields_and_exact_input(monkeypatch):
    import hashlib

    payload = json.loads(recipe.request_body("T", "A"))
    del payload["state"]
    assert recipe.recipe_id == hashlib.sha256(json.dumps(payload).encode()).hexdigest()
    signature = recipe.fingerprint("T", "A")
    assert signature != recipe.fingerprint("T", "A", version="other")
    assert signature != recipe.fingerprint("TA", "")
    monkeypatch.setattr(recipe, "recipe_id", "different")
    assert signature != recipe.fingerprint("T", "A")
