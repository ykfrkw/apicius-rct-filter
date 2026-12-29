"""Purpose: Test the local commands with no external calls or real credentials.
Inputs: Synthetic reference files and deterministic service responses.
Outputs: Confirmation, limits, reports, recovery and selection assertions.
Depends: pytest, cli, recipe, transport, test_jev and test_lookup.
"""

import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_jev import Script, answer
from test_lookup import article, xml

from rct_filter import jev_client, recipe
from rct_filter.budget import USD_PER_INPUT_TOKEN, estimate
from rct_filter.cli import main
from rct_filter.transport import Response


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def report(folder):
    return json.loads((folder / "method-report.json").read_text(encoding="utf-8"))


def test_confirm_default_no_and_public_gate(workspace, monkeypatch, capsys):
    source, folder = workspace
    source.write_text("title,abstract\nTrial,Text\nBroken,Row,Extra")
    script = Script(answer())
    command = ["score", source.name, "--no-lookup"]
    prompts = []
    monkeypatch.setattr("builtins.input", lambda message: prompts.append(message) or "")
    assert main(command, transport=script) == 0
    assert prompts == ["1 to score. Estimated cost: up to $0.01. Continue? [y/N] "]
    assert not script.requests and not folder.exists()
    monkeypatch.setattr("builtins.input", lambda message: "y")
    assert main(command, transport=script) == 0
    output = capsys.readouterr()
    assert "Unreadable records at lines: 3" in output.err
    assert "Recommended" not in output.out and "0.12" not in output.out
    assert output.out.endswith(
        "Next: rct-filter split references-rct --cutoff <0 to 1>\n"
    )
    assert "Higher = more like an RCT report" in output.out
    assert "0.12" not in (folder / "method-report.txt").read_text()
    monkeypatch.setattr(recipe, "ACCURACY", (3, 1_000))
    assert main(command, transport=script) == 0
    assert len(script.requests) == 1
    assert capsys.readouterr().out.endswith(
        "Recommended cutoff 0.12: chosen after testing, missed 3 of 1,000\n"
        "trial reports.\nNext: rct-filter split references-rct --cutoff 0.12\n"
    )


def test_enrichment_changed_input_and_offline_split(workspace, monkeypatch, capsys):
    source, _ = workspace
    folder = Path("custom output")
    source.write_text("7")
    script = Script(xml(article(doi="")), answer(0))
    command = ["score", source.name, "--output", str(folder), "--yes"]
    assert main(command, transport=script) == 0
    details = report(folder)
    assert details["supplemented_fields"] == {"pubmed": {"title": 1, "abstract": 1}}
    assert details["recipe_id"] == recipe.recipe_id
    assert (
        details["question"] == json.loads(script.requests[1].body)["questions"]["trial"]
    )
    assert details["first_scored_at"] and details["reported_at"]
    assert details["selected_by"] is None and details["cutoff"] is None
    assert "Scores are not probabilities" in details["methods"]
    assert "APICIUS RCT Filter (Jev 1.16.0, no cutoff)" in details["methods"]
    source.write_text("8")
    assert main(command, transport=script) == 1
    assert "input file has changed" in capsys.readouterr().err
    monkeypatch.setattr(jev_client, "os", SimpleNamespace(getenv=lambda name: None))
    for choice, answer_value, identified, removed in [
        (["--all"], [], "Unknown", "Not applied"),
        (["--cutoff", "0"], ["--complete-search", "no"], "Not recorded", "0"),
        (["--cutoff", "1"], ["--complete-search", "yes"], "1", "1"),
    ]:
        assert (
            main(["split", str(folder), *choice, *answer_value], transport=script) == 0
        )
        flow = {
            row["Item"]: row["Count"] for row in read_csv(folder / "prisma-counts.csv")
        }
        assert flow["Records identified"] == identified
        assert flow["Removed by automation tool"] == removed
        assert flow["Records actually screened"] == "Not recorded"
        assert flow["Removed for other reasons"] == "Not recorded"
        assert len(read_csv(folder / "for-screening.csv")) == (removed != "1")
        assert "0.12" not in report(folder)["methods"]
    assert len(script.requests) == 2
    for path in folder.rglob("*"):
        if path.is_file():
            assert b"synthetic-key" not in path.read_bytes()


@pytest.mark.parametrize(
    "content, diagnostic",
    [
        ("", "No readable records"),
        ("\x00", "No readable records"),
        ("title\nTrial", "No abstracts found"),
        ("title,pmid,abstract\nOne,1,A\nTwo,1,B", "No records scored"),
    ],
)
def test_no_eligible_content(workspace, capsys, content, diagnostic):
    source, folder = workspace
    source.write_text(content)
    script = Script()
    assert main(["score", source.name, "--no-lookup", "--yes"], transport=script) == 1
    assert not script.requests and diagnostic in capsys.readouterr().err
    if content.startswith("title"):
        assert read_csv(folder / "all-scores.csv")[0]["hold_reason"]


def test_missing_key_file_and_broken_state(workspace, capsys, monkeypatch):
    source, folder = workspace
    command = ["score", source.name, "--yes"]
    script = Script()
    assert main(command, transport=script) == 1
    assert "File not found" in capsys.readouterr().err
    source.write_text("7")
    monkeypatch.setattr(jev_client, "os", SimpleNamespace(getenv=lambda name: None))
    assert main(command, transport=script) == 1
    assert capsys.readouterr().err == "Set TYPESAFE_AI_API_KEY, then run this again.\n"
    folder.mkdir()
    (folder / "state.json").write_text("{")
    assert main(["split", folder.name, "--all"], transport=script) == 1
    assert "damaged" in capsys.readouterr().err and not script.requests


@pytest.mark.parametrize("limit", ["0", "NaN", "-1", "Infinity", "broken"])
def test_maximum_blocks_dispatch(workspace, capsys, limit):
    source, _ = workspace
    source.write_text("title,abstract\nA,B")
    script = Script()
    assert (
        main(["score", source.name, "--max-usd", limit, "--yes"], transport=script) == 1
    )
    assert "--max-usd" in capsys.readouterr().err and not script.requests


def test_uncertainty_retry_and_exact_cumulative_limit(workspace, capsys):
    source, folder = workspace
    source.write_text("title,abstract\nA,B")
    amount = estimate(recipe.request_body("A", "B")) * USD_PER_INPUT_TOKEN
    script = Script(TimeoutError(), answer())
    command = ["score", source.name, "--yes", "--max-usd", str(amount)]
    assert main(command, transport=script) == 1
    assert report(folder)["hold_reasons"] == {"uncertain": 1}
    assert main(command, transport=script) == 1
    assert main([*command, "--retry-uncertain"], transport=script) == 1
    assert len(script.requests) == 1 and "--max-usd" in capsys.readouterr().err
    command[-1] = str(2 * amount)
    assert main([*command, "--retry-uncertain"], transport=script) == 0
    assert len(script.requests) == 2 and report(folder)["counts"]["scored"] == 1


@pytest.mark.parametrize(
    "reply, message",
    [
        (answer(model="old"), "different model version"),
        (Response(401), "refused"),
        (Response(400), "Scoring stopped"),
    ],
)
def test_global_errors_and_resume(workspace, capsys, reply, message):
    source, folder = workspace
    source.write_text("title,abstract\n" + "Trial,Text\n" * 6)
    number = 5 if reply.status == 400 else 1
    script = Script(*([reply] * number), *([answer()] * 6))
    command = ["score", source.name, "--yes"]
    assert main(command, transport=script) == 1
    output = capsys.readouterr()
    assert message in output.err and "Recommended" not in output.out
    assert len(script.requests) == number and not report(folder)["counts"]["scored"]
    assert main(command, transport=script) == 0 and len(script.requests) == number + 6


@pytest.mark.parametrize(
    "args", [[], ["--all", "--cutoff", "0.2"], ["--cutoff", "bad"]]
)
def test_split_requires_one_selection(args):
    with pytest.raises(SystemExit) as failure:
        main(["split", "example", *args], transport=Script())
    assert failure.value.code == 2


@pytest.mark.parametrize("cutoff", ["-1", "nan", "inf", "1.01"])
def test_cutoff_boundaries(capsys, cutoff):
    assert main(["split", "example", "--cutoff", cutoff], transport=Script()) == 1
    assert "0 to 1" in capsys.readouterr().err


def test_interrupted_send_needs_explicit_confirmation(workspace, capsys):
    source, folder = workspace
    source.write_text("title,abstract\nTrial,Text")

    class Interrupted(Script):
        def send(self, request):
            if not self.requests:
                self.requests.append(request)
                raise KeyboardInterrupt
            return super().send(request)

    script = Interrupted(answer())
    command = ["score", source.name, "--yes"]
    assert main(command, transport=script) == 130
    assert "Interrupted" in capsys.readouterr().err
    assert main(command, transport=script) == 1 and len(script.requests) == 1
    assert (
        json.loads((folder / "checkpoints/1.json").read_text())["status"] == "uncertain"
    )
    assert report(folder)["hold_reasons"] == {"uncertain": 1}
    assert main([*command, "--retry-uncertain"], transport=script) == 0
    assert len(script.requests) == 2 and report(folder)["counts"]["scored"] == 1
    checkpoint = json.loads((folder / "checkpoints/1.json").read_text())
    assert checkpoint["prior_tokens"] == estimate(recipe.request_body("Trial", "Text"))


def test_atomic_failure_keeps_existing_output(workspace, monkeypatch):
    from rct_filter.state import write_text

    source, _ = workspace
    source.write_text("original")

    def fail_replace(path, destination):
        assert path.read_text() == "replacement"
        raise OSError("Cannot replace")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError):
        write_text(source, "replacement")
    assert source.read_text() == "original" and list(Path(".").iterdir()) == [source]


def test_malformed_checkpoint_does_not_trigger_new_request(workspace, capsys):
    source, folder = workspace
    source.write_text("title,abstract\nTrial,Text")
    script = Script(answer())
    command = ["score", source.name, "--yes"]
    assert main(command, transport=script) == 0
    (folder / "checkpoints/1.json").write_text('{"prior_tokens": -1}')
    assert main(command, transport=script) == 1
    assert "damaged" in capsys.readouterr().err and len(script.requests) == 1
