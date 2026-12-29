"""Purpose: Exercise crash recovery, reuse and concurrent admission limits.
Inputs: Synthetic records, in-memory checkpoints and scripted Jev replies.
Outputs: Dispatch, spending, retention and retry assertions.
Depends: pytest, scoring, recipe, transport, records, budget and jev_client.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from threading import Barrier, Event

import pytest

from rct_filter.budget import USD_PER_INPUT_TOKEN, Budget, estimate
from rct_filter.jev_client import JevClient
from rct_filter.recipe import MODEL, fingerprint, request_body
from rct_filter.records import UniqueRecord
from rct_filter.scoring import Checkpoint, score_records
from rct_filter.transport import Response


class MemoryStore:
    def __init__(self, cache=()):
        self.entries = {}
        self.cache = cache
        self.history = []

    def load(self, record_id):
        return self.entries.get(record_id)

    def save(self, record_id, checkpoint):
        self.history.append((record_id, checkpoint.status))
        self.entries[record_id] = checkpoint

    def reusable(self, signature):
        return self.cache


class Service:
    def __init__(self, effect=None):
        self.calls = []
        self.effect = effect

    def send(self, request):
        title = json.loads(request.body)["state"]["title"]
        self.calls.append(title)
        if self.effect:
            response = self.effect(title)
            if response:
                return response
        return Response(
            200,
            json.dumps(
                {
                    "model": MODEL,
                    "answers": {"trial": {"noul": 0.12}},
                    "usage": {"input_tokens": 10},
                }
            ).encode(),
        )


def records(count):
    return [
        UniqueRecord(number, (), f"T{number}", "A", pmid=str(number))
        for number in range(1, count + 1)
    ]


def run(items, store, service, budget=None, **options):
    return score_records(
        items, store, JevClient("test", service), budget or Budget(10000, 1), **options
    )


@pytest.mark.parametrize("dollars", [True, False])
def test_reservations_are_atomic_at_both_exact_limits(dollars):
    budget = Budget(100 if dollars else 10, USD_PER_INPUT_TOKEN * 10 if dollars else 1)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(budget.reserve, [b"abc"] * 32))
    approved = [result for result in results if result]
    assert len(approved) == 5
    assert budget.tokens == 10 and budget.usd == Decimal("0.00000042")
    budget.settle(approved[0], None)
    assert budget.reserve(b"x") is None
    budget.settle(approved[1], 1)
    assert budget.reserve(b"x")
    with pytest.raises(ValueError):
        budget.settle(approved[1], 0)


@pytest.mark.parametrize(
    ("tokens", "limit"), [(-1, 1), (1, -1), (1, "NaN"), (1, "Infinity")]
)
def test_invalid_limits(tokens, limit):
    with pytest.raises(ValueError):
        Budget(tokens, limit)


def test_stops_before_limit_and_recovers_unused_reservations():
    amount = estimate(request_body("T1", "A"))
    for cap, expected in [(amount - 1, 0), (amount, 1), (amount + 20, 3)]:
        budget = Budget(cap, 1)
        service = Service()
        result = run(records(5), MemoryStore(), service, budget)
        assert result.stopped == "budget"
        assert len(service.calls) == expected
        assert budget.tokens == expected * 10
        assert result.records[expected].hold_reason == "not_scored"


@pytest.mark.parametrize("status", [200, 401, 402, 403])
def test_first_global_error_prevents_second_dispatch(status):
    service = Service(lambda title: Response(status, b'{"model":"old"}'))
    result = run(records(8), MemoryStore(), service)
    assert result.stopped == ("wrong_model" if status == 200 else "refused")
    assert service.calls == ["T1"] and not result.scores


def test_three_stops_resume_only_unsent_records():
    stop = Event()
    store = MemoryStore()
    service = Service(lambda title: stop.set())
    for expected in range(1, 4):
        stop.clear()
        result = run(records(4), store, service, stop=stop)
        assert result.stopped == "cancelled" and len(result.scores) == expected
    result = run(records(4), store, service, stop=Event())
    assert service.calls == ["T1", "T2", "T3", "T4"]
    assert store.history == [
        (number, status) for number in range(1, 5) for status in ("sending", "scored")
    ]
    assert len(result.scores) == 4


def test_default_workers_drain_after_stop():
    stop = Event()
    barrier = Barrier(4, action=stop.set, timeout=3)

    def synchronize(title):
        if title != "T1":
            barrier.wait()

    result = run(records(9), MemoryStore(), Service(synchronize), stop=stop)
    assert result.stopped == "cancelled"
    assert set(result.scores) == {1, 2, 3, 4, 5}


def test_leftover_sending_and_disconnect_require_explicit_retry():
    store = MemoryStore()
    store.entries[1] = Checkpoint(fingerprint("T1", "A"), None, "1", "sending")
    service = Service(lambda title: Response(200, b"bad"))
    budget = Budget(1000, 1)
    for _ in range(3):
        result = run(records(2), store, service, budget)
        assert [record.hold_reason for record in result.records] == ["uncertain"] * 2
    assert service.calls == ["T2"]
    assert budget.tokens == estimate(request_body("T2", "A"))
    assert store.history[0] == (1, "uncertain")
    assert len(run(records(2), store, Service(), retry_uncertain=True).scores) == 2


def test_reuse_checks_exact_text_identifiers_recipe_and_model():
    original = MemoryStore()
    run(records(1), original, Service())
    saved = original.load(1)
    assert len(saved.signature) == 64
    for change in ({"title": "t1"}, {"abstract": " A"}, {"pmid": "2"}, {"pmid": None}):
        service = Service()
        run([replace(records(1)[0], **change)], MemoryStore([saved]), service)
        assert len(service.calls) == 1
    for stale in (
        replace(saved, signature="old"),
        replace(saved, score=replace(saved.score, model="old")),
    ):
        service = Service()
        run(records(1), MemoryStore([stale]), service)
        assert service.calls == ["T1"]
    for identifier in ("1", None):
        store = MemoryStore([replace(saved, pmid=identifier)])
        result = run(
            [replace(records(1)[0], pmid=identifier)], store, Service(), Budget(0, 0)
        )
        assert result.scores == {1: 0.12}
        assert store.load(1).reused and store.load(1).scored_at == saved.scored_at
        assert store.load(1).tokens == 0


def test_no_eligible_records_and_resumable_failure():
    service = Service(lambda title: Response(400))
    store = MemoryStore()
    items = [
        UniqueRecord(1, ()),
        UniqueRecord(2, (), abstract="A", hold_reason="conflicting_details"),
    ]
    assert not run([], store, service).records
    assert not run(items, store, service).scores and not service.calls
    budget = Budget(1000, 1)
    result = run(records(1), store, service, budget)
    assert result.records[0].hold_reason == "failed" and budget.tokens == 0
    assert run(result.records, store, Service()).scores == {1: 0.12}


def test_uncertain_input_without_checkpoint_needs_explicit_retry():
    items = [replace(records(1)[0], hold_reason="uncertain")]
    service = Service()
    result = run(items, MemoryStore(), service)
    assert not service.calls and result.records[0].hold_reason == "uncertain"
    assert run(items, MemoryStore(), service, retry_uncertain=True).scores == {1: 0.12}


def test_stop_during_retry_delay_prevents_another_submission():
    stop = Event()
    service = Service(lambda title: Response(429, retry_after="1"))
    client = JevClient("test", service, lambda delay: stop.set())
    result = score_records(
        records(3), MemoryStore(), client, Budget(1000, 1), stop=stop
    )
    assert service.calls == ["T1"]
    assert result.stopped == "cancelled"


def test_crash_before_result_commit_leaves_uncertain_and_does_not_resend():
    class CrashStore(MemoryStore):
        def save(self, record_id, checkpoint):
            if checkpoint.status == "scored":
                raise OSError("Interrupted write")
            super().save(record_id, checkpoint)

    store = CrashStore()
    service = Service()
    with pytest.raises(OSError):
        run(records(1), store, service)
    assert store.load(1).status == "sending"
    for _ in range(3):
        assert run(records(1), store, service).records[0].hold_reason == "uncertain"
    assert service.calls == ["T1"]


def test_unexpected_usage_above_reserved_ceiling_is_visible_and_pauses_run():
    limit = estimate(request_body("T1", "A"))
    budget = Budget(limit, 1)
    service = Service(
        lambda title: Response(
            200,
            json.dumps(
                {
                    "model": MODEL,
                    "answers": {"trial": {"noul": 1}},
                    "usage": {"input_tokens": limit + 1},
                }
            ).encode(),
        )
    )
    result = run(records(1), MemoryStore(), service, budget)
    assert budget.tokens == limit + 1
    assert result.stopped == "budget"
    assert not budget.reserve(b"x")


def test_five_consecutive_failures_reopen_only_that_streak():
    store = MemoryStore()
    service = Service(lambda title: None if title == "T5" else Response(400))
    result = run(records(12), store, service, workers=1)
    assert result.stopped == "unavailable" and len(service.calls) == 10
    assert [record.hold_reason for record in result.records] == ["failed"] * 4 + [
        None
    ] + ["not_scored"] * 7
    assert all(store.load(number).status == "not_scored" for number in range(6, 11))
    resumed = run(records(12), store, Service())
    assert len(resumed.scores) == 12


def test_parallel_outage_stops_after_five_even_after_success():
    store = MemoryStore()
    service = Service(lambda title: None if title == "T1" else Response(400))
    result = run(records(18), store, service)
    assert result.stopped == "unavailable"
    assert result.scores == {1: 0.12} and len(service.calls) == 6
    assert all(item.hold_reason == "not_scored" for item in result.records[1:])
