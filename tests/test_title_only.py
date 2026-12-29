"""Purpose: Verify that titles alone are scored only when chosen, and then select.
Inputs: Synthetic references without abstracts and scripted Jev replies.
Outputs: Assertions on requests, holds, exports, totals and command behavior.
Depends: pytest, engine modules, test_cli, test_jev and test_scoring fixtures.
"""

import csv
import io
import json
from dataclasses import replace
from datetime import UTC, datetime
from threading import Event

import pytest
from test_cli import read_csv, report
from test_jev import Script, answer
from test_scoring import MemoryStore, Service

from rct_filter.budget import Budget
from rct_filter.cli import main
from rct_filter.counts import Counts, counts, prisma
from rct_filter.eligibility import Workload, is_title_only, workload
from rct_filter.exports import export_csv, export_ris
from rct_filter.jev_client import JevClient, Score
from rct_filter.recipe import MODEL, fingerprint, recipe_id, request_body
from rct_filter.records import SourceRow, UniqueRecord
from rct_filter.scoring import Checkpoint, score_records
from rct_filter.split import split
from rct_filter.transport import Response

RECORDS = (
    UniqueRecord(1, (SourceRow(1, "csv"),), "T1", "A", pmid="1"),
    UniqueRecord(2, (SourceRow(2, "csv"),), "T2", pmid="2", hold_reason="no_abstract"),
    UniqueRecord(3, (SourceRow(3, "csv"),), None, pmid="3", hold_reason="no_abstract"),
    UniqueRecord(4, (SourceRow(4, "csv"),), " ", pmid="4", hold_reason="no_abstract"),
    UniqueRecord(
        5, (SourceRow(5, "csv"),), "T5", pmid="5", hold_reason="conflicting_details"
    ),
    UniqueRecord(
        6,
        (SourceRow(6, "csv"),),
        "T6",
        "A",
        pmid="6",
        hold_reason="conflicting_details",
    ),
)


def titles(service, store=None, items=RECORDS, budget=None, **options):
    return score_records(
        items,
        store or MemoryStore(),
        JevClient("test", service),
        budget or Budget(10000, 1),
        with_titles=True,
        **options,
    )


def test_only_consistent_references_with_a_title_are_sent():
    service = Service()
    result = titles(service)
    assert service.calls == ["T1", "T2"]
    assert result.scores == {1: 0.12, 2: 0.12} and result.stopped is None
    assert [item.hold_reason for item in result.records] == [
        None,
        None,
        "no_abstract",
        "no_abstract",
        "conflicting_details",
        "conflicting_details",
    ]
    assert workload(RECORDS) == Workload(scorable=1, title_only=1)
    assert [item.id for item in RECORDS if is_title_only(item)] == [2]


def test_request_matches_validation_and_recipe_is_unchanged():
    script = Script(answer())
    titles(script, items=RECORDS[1:2])
    body = json.loads(script.requests[0].body)
    assert body["state"] == {"title": "T2", "abstract": ""}
    assert request_body("T2", None) == request_body("T2", "")
    assert fingerprint("T2", None) == fingerprint("T2", "")
    assert recipe_id.startswith("d5ac542a9734fc6c")


def test_a_title_never_shares_a_score_with_a_record_that_has_an_abstract():
    alone = Checkpoint(
        fingerprint("T1", None), None, "1", "scored", Score(0.9, 1, MODEL)
    )
    store = MemoryStore([replace(alone, scored_at=datetime.now(UTC))])
    service = Service()
    assert titles(service, store, RECORDS[:1]).scores == {1: 0.12}
    assert service.calls == ["T1"]
    # Moving text between the two fields must not give the same key either.
    keys = {fingerprint(*pair) for pair in (("T A", None), ("T", "A"), (None, "T A"))}
    assert len(keys) == 3


def test_titles_are_not_sent_by_default():
    service = Service()
    result = score_records(
        RECORDS, MemoryStore(), JevClient("test", service), Budget(10000, 1)
    )
    assert service.calls == ["T1"] and not result.title_scores
    assert result.records[1].hold_reason == "no_abstract"


@pytest.mark.parametrize("cutoff", [0, 0.12, 1, None])
@pytest.mark.parametrize("score", [0, 0.12, 1])
def test_any_title_score_stays_held_at_any_cutoff(cutoff, score):
    # The hold decides: a score left over from another choice excludes nothing.
    result = split(RECORDS[:2], {1: 0.5, 2: score}, cutoff)
    assert result.held == (RECORDS[1],) and RECORDS[1] in result.for_screening
    scored = replace(RECORDS[1], hold_reason=None)
    chosen = split([scored], {2: score}, cutoff)
    assert not chosen.held
    assert bool(chosen.below) == (cutoff is not None and score < cutoff)
    totals = counts(2, split(RECORDS[:2], {1: 0}, 0.12))
    assert totals == Counts(2, 0, 2, 0, 1, 1) and totals.scored == 1
    assert prisma(totals, "yes", 0.12).removed_by_automation == 1


@pytest.mark.parametrize(
    "reply", [Response(400), Response(401), Response(200, b"bad"), answer(model="old")]
)
def test_a_failed_title_stays_for_screening(reply):
    store = MemoryStore()
    result = titles(Script(reply), store, RECORDS[1:2])
    assert not result.scores and result.records[0].hold_reason
    assert split(result.records, result.scores, 1).for_screening == result.records


def test_uncertain_titles_are_not_resent_and_scores_are_reused():
    store = MemoryStore()
    store.entries[2] = Checkpoint(fingerprint("T2", ""), None, "2", "sending")
    service = Service()
    only = RECORDS[1:2]
    assert not titles(service, store, only).scores and not service.calls
    assert titles(service, store, only, retry_uncertain=True).scores == {2: 0.12}
    saved = store.load(2)
    again = MemoryStore([saved])
    assert titles(service, again, only, Budget(0, 0)).scores == {2: 0.12}
    assert service.calls == ["T2"] and again.load(2).reused


def test_budget_and_stop_leave_titles_unsent():
    service = Service()
    assert titles(service, budget=Budget(0, 0)).stopped == "budget"
    stop = Event()
    stop.set()
    assert titles(service, stop=stop).stopped == "cancelled"
    assert not service.calls


def test_exports_tell_what_a_score_was_made_from():
    scores, title_scores = {1: 0.5}, {1: 0.9, 2: 0.03, 5: 0.7}
    output = export_csv(RECORDS, scores, "model", title_scores)
    rows = list(csv.DictReader(io.StringIO(output.removeprefix("\ufeff"), newline="")))
    assert [row["score"] for row in rows] == ["0.5", "", "", "", "", ""]
    assert [row["title_only_score"] for row in rows] == ["", "0.03", "", "", "", ""]
    assert rows[1]["hold_reason"] == "no_abstract" and rows[1]["model"] == "model"
    text = export_ris(RECORDS, scores, "model", title_scores)
    assert text.count("title-only reference score") == 1
    assert (
        "APICIUS RCT Filter title-only reference score: 0.03 (not used to select"
        in text
    )
    assert text.count("APICIUS RCT Filter score:") == 1
    assert "title-only" not in export_ris(RECORDS, scores, "model")
    chosen = replace(RECORDS[1], hold_reason=None)
    text = export_ris([RECORDS[0], chosen], {1: 0.5, 2: 0.03}, "model")
    assert "score: 0.03; model: model; from the title alone\n" in text
    assert text.count("from the title alone") == 1


LIST = "title,abstract\nTrial,Text\nMissing,\n,Only text\nAnother,"


class ByTitle:
    """Reply by title, because requests may leave in any order."""

    def __init__(self, scores):
        self.scores = scores
        self.sent = []

    def send(self, request):
        state = json.loads(request.body)["state"]
        self.sent.append(state)
        return answer(self.scores[state["title"]])


VALUES = {"Trial": 0.9, "Missing": 0.01, "": 0.8, "Another": 0.7}


def run(source, script, *extra):
    command = ["score", source.name, "--no-lookup", "--yes", *extra]
    return main(command, transport=script)


def test_command_keeps_titles_by_default(workspace, capsys):
    source, folder = workspace
    source.write_text(LIST)
    script = Script(answer(0.9), answer(0.8))
    assert run(source, script) == 0
    assert "2 to score. Estimated" in capsys.readouterr().out
    assert main(["split", folder.name, "--cutoff", "0.95"]) == 0
    kept = read_csv(folder / "for-screening.csv")
    assert [row["title"] for row in kept] == ["Missing", "Another"]
    details = report(folder)
    assert details["records_without_abstract"] == "kept for screening"
    assert details["counts"]["title_only_scored"] == 0
    assert "We kept 2 records without an abstract for screening." in details["methods"]


def test_command_scores_and_selects_titles_when_asked(workspace, capsys):
    source, folder = workspace
    source.write_text(LIST)
    script = ByTitle(VALUES)
    assert run(source, script, "--score-titles") == 0
    assert "4 to score, 2 of them by title alone." in capsys.readouterr().out
    assert {"title": "Missing", "abstract": ""} in script.sent
    # A resume keeps the choice without the option.
    assert run(source, script) == 0 and len(script.sent) == 4
    cutoff = ["--cutoff", "0.12", "--complete-search", "yes"]
    assert main(["split", folder.name, *cutoff]) == 0
    (row,) = read_csv(folder / "left-out.csv")
    assert (row["title"], row["score"], row["title_only_score"]) == (
        "Missing",
        "0.01",
        "",
    )
    flow = (folder / "prisma-counts.csv").read_text()
    assert "Removed by automation tool,1" in flow and "Records to screen,3" in flow
    details = report(folder)
    assert details["records_without_abstract"] == "scored by title"
    assert details["counts"]["scored"] == 4
    assert details["counts"]["title_only_scored"] == 2
    assert details["hold_reasons"] == {}
    assert "include 2 records without an abstract" in details["methods"]


def test_titles_can_be_added_to_a_folder_scored_before(workspace):
    source, folder = workspace
    source.write_text(LIST)
    script = Script(answer(), answer(), answer(0.3), Response(401), answer(0.4))
    assert run(source, script) == 0
    saved = json.loads((folder / "state.json").read_text())
    # Folders of earlier versions do not have the choice, and read as "keep".
    del saved["score_titles"]
    (folder / "state.json").write_text(json.dumps(saved))
    assert run(source, script) == 0 and len(script.requests) == 2
    assert run(source, script, "--score-titles") == 1
    assert run(source, script) == 0
    assert [row["score"] for row in read_csv(folder / "all-scores.csv")][1::2] == [
        "0.3",
        "0.4",
    ]


def test_reference_scores_of_an_earlier_version_still_decide_nothing(workspace):
    source, folder = workspace
    source.write_text(LIST)
    assert run(source, ByTitle(VALUES), "--score-titles") == 0
    saved = json.loads((folder / "state.json").read_text())
    (folder / "state.json").write_text(json.dumps({**saved, "score_titles": False}))
    assert main(["split", folder.name, "--cutoff", "0.12"]) == 0
    held = read_csv(folder / "held.csv")
    assert [row["title_only_score"] for row in held] == ["0.01", "0.7"]
    assert read_csv(folder / "left-out.csv") == []
    assert report(folder)["counts"]["title_only_scored"] == 2
