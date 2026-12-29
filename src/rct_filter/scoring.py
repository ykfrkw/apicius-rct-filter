"""Purpose: Coordinate resumable scoring for a single list and owner.
Inputs: Unique records, a scoped store, Jev client, budget and stop signal.
Outputs: Per-record checkpoints, exportable results and the reason for stopping.
Depends: budget, eligibility, jev_client, recipe, records and Python standard library.
"""

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from queue import SimpleQueue
from threading import Event
from typing import Literal, Protocol

from .budget import Budget
from .eligibility import is_requested
from .jev_client import Failure, JevClient, Score, WrongModelVersion
from .recipe import MODEL, fingerprint, request_body
from .records import HoldReason, UniqueRecord


@dataclass(frozen=True, slots=True)
class Checkpoint:
    signature: str
    doi: str | None
    pmid: str | None
    status: Literal["sending", "scored", "uncertain", "failed", "not_scored"]
    score: Score | None = None
    scored_at: datetime | None = None
    reused: bool = False
    tokens: int = 0
    http_status: int | None = None

    def matches(self, other: "Checkpoint") -> bool:
        if self.signature != other.signature:
            return False
        if not (self.doi or self.pmid or other.doi or other.pmid):
            return True
        return bool(
            (self.doi and self.doi == other.doi)
            or (self.pmid and self.pmid == other.pmid)
        )


class Store(Protocol):
    """Load and save within one list. Search only this owner's unexpired scores."""

    def load(self, record_id: int) -> Checkpoint | None: ...
    def save(self, record_id: int, checkpoint: Checkpoint) -> None: ...
    def reusable(self, signature: str) -> Iterable[Checkpoint]: ...


type Stopped = (
    Literal["budget", "cancelled", "wrong_model", "refused", "unavailable"] | None
)


@dataclass(frozen=True, slots=True)
class Run:
    """`title_scores` are references of earlier runs, made before titles could be chosen.
    They stay apart so that no selection or total can use them."""

    records: tuple[UniqueRecord, ...]
    scores: dict[int, float]
    stopped: Stopped
    title_scores: dict[int, float] = field(default_factory=dict)


def _prepare(record: UniqueRecord, store: Store, retry_uncertain: bool) -> Checkpoint:
    pending = Checkpoint(
        fingerprint(record.title, record.abstract),
        record.doi,
        record.pmid,
        "not_scored",
    )
    previous = store.load(record.id)
    if previous and previous.status == "sending":
        previous = replace(previous, status="uncertain")
        store.save(record.id, previous)
    if not retry_uncertain and previous and previous.status == "uncertain":
        return previous
    if (
        previous
        and pending.matches(previous)
        and previous.status == "scored"
        and previous.score
        and previous.score.model == MODEL
    ):
        return previous
    if record.hold_reason == "uncertain" and not retry_uncertain:
        return replace(pending, status="uncertain")
    for candidate in store.reusable(pending.signature):
        if (
            candidate.status == "scored"
            and candidate.score
            and candidate.scored_at
            and candidate.score.model == MODEL
            and pending.matches(candidate)
        ):
            reused = replace(
                pending,
                status="scored",
                score=candidate.score,
                scored_at=candidate.scored_at,
                reused=True,
            )
            store.save(record.id, reused)
            return reused
    return pending


def score_records(
    records: Iterable[UniqueRecord],
    store: Store,
    client: JevClient,
    budget: Budget,
    *,
    workers: int = 4,
    stop: Event | None = None,
    retry_uncertain: bool = False,
    with_titles: bool = False,
) -> Run:
    """Run one coordinator per list. Store operations stay on the calling thread.

    Without `with_titles`, no title without an abstract is sent, and the record is held.
    """
    if workers < 1:
        raise ValueError("At least one worker is required")
    original = tuple(records)
    checkpoints = {}
    queue = []
    for record in original:
        if not is_requested(record, with_titles):
            continue
        saved = _prepare(record, store, retry_uncertain)
        checkpoints[record.id] = saved
        if saved.status == "not_scored":
            queue.append(record)

    abort = Event()

    def cancelled() -> bool:
        return abort.is_set() or (stop is not None and stop.is_set())

    def submit_record(record: UniqueRecord):
        outcome = client.score(record.title, record.abstract or "", cancelled=cancelled)
        if isinstance(outcome, WrongModelVersion) or (
            isinstance(outcome, Failure) and outcome.fatal
        ):
            abort.set()
        return outcome

    stopped = None
    active = {}
    finished = SimpleQueue()
    failures = []
    position = 0
    # Verify the model on a single live request before allowing parallel work.
    capacity = 1
    with ThreadPoolExecutor(max_workers=workers) as executor:
        while active or position < len(queue):
            # Bound outstanding work so an outage cannot trigger a sixth failure.
            slots = min(capacity, 5 - len(failures))
            while not stopped and position < len(queue) and len(active) < slots:
                if abort.is_set():
                    break
                if stop and stop.is_set():
                    stopped = "cancelled"
                    break
                record = queue[position]
                reservation = budget.reserve(
                    request_body(record.title, record.abstract)
                )
                if reservation is None:
                    # Pending estimates can shrink when actual usage arrives.
                    if not active:
                        stopped = "budget"
                    break
                pending = checkpoints[record.id]
                try:
                    store.save(
                        record.id,
                        replace(pending, status="sending", tokens=reservation.tokens),
                    )
                except BaseException:
                    budget.settle(reservation, 0)
                    raise
                future = executor.submit(submit_record, record)
                active[future] = (record.id, reservation)
                future.add_done_callback(finished.put)
                position += 1
            if not active:
                break
            future = finished.get()
            record_id, reservation = active.pop(future)
            pending = checkpoints[record_id]
            outcome = future.result()
            usage = None
            if not isinstance(outcome, Failure) or outcome.fatal:
                failures.clear()
            if isinstance(outcome, Score):
                capacity = workers
                usage = outcome.input_tokens
                result = replace(
                    pending,
                    status="scored",
                    score=outcome,
                    scored_at=datetime.now(UTC),
                )
            elif isinstance(outcome, WrongModelVersion):
                stopped = "wrong_model"
                usage = outcome.input_tokens
                result = pending
            elif isinstance(outcome, Failure):
                usage = 0
                if outcome.fatal:
                    stopped = stopped or "refused"
                result = replace(pending, status="failed", http_status=outcome.status)
                if stopped == "unavailable":
                    result = pending
                elif not outcome.fatal and not cancelled():
                    failures.append(record_id)
                    if len(failures) == 5:
                        stopped = "unavailable"
                        abort.set()
                        result = pending
                        for failed_id in failures[:-1]:
                            reset = replace(
                                checkpoints[failed_id],
                                status="not_scored",
                                http_status=None,
                            )
                            store.save(failed_id, reset)
                            checkpoints[failed_id] = reset
            else:
                result = replace(pending, status="uncertain")
            budget.settle(reservation, usage)
            if budget.exceeded:
                stopped = stopped or "budget"
                abort.set()
            result = replace(
                result, tokens=reservation.tokens if usage is None else usage
            )
            store.save(record_id, result)
            checkpoints[record_id] = result

    scores = {}
    output = []
    for record in original:
        saved = checkpoints.get(record.id)
        reason: HoldReason | None = record.hold_reason or "no_abstract"
        if saved and saved.score:
            scores[record.id] = saved.score.value
            reason = None
        elif saved:
            reason = saved.status
        output.append(replace(record, hold_reason=reason))
    return Run(tuple(output), scores, stopped)
