"""Purpose: Verify the complete example through both command entry points.
Inputs: Synthetic references, fake PubMed and Jev and a simulated interrupt.
Outputs: Dispatch, row lineage, count and selection assertions after resumption.
Depends: pytest, cli, lookup, test_acceptance, test_cli, test_jev and test_lookup.
"""

import json
import signal
from functools import partial

from test_acceptance import reference_file
from test_cli import read_csv, report
from test_jev import answer
from test_lookup import Script, article, query, xml

from rct_filter import cli, recipe
from rct_filter.lookup import RateLimiter
from rct_filter.parsers import parse


class Service(Script):
    def __init__(self):
        super().__init__()
        self.scored = []
        self.titles = []
        self.fetches = 0

    def send(self, request):
        if request.host == "eutils.ncbi.nlm.nih.gov":
            self.fetches += 1
            return xml(
                *(
                    article(pmid, doi="", title="", abstract="")
                    for pmid in query(request)["id"][0].split(",")
                )
            )
        number = int(json.loads(request.body)["state"]["title"].split()[1])
        if number > 2970:
            self.titles.append(number)
            return answer(0.01)
        self.scored.append(number)
        if len(self.scored) == 1:
            signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
        return answer(0.12 if number <= 1430 else 0.119999999999)


def test_example_through_interrupt_resume_and_split(workspace, capsys, monkeypatch):
    source, folder = workspace
    source.write_bytes(reference_file())
    service = Service()
    limiter = RateLimiter(lambda: service.now, service.advance)
    monkeypatch.setattr(cli, "lookup", partial(cli.lookup, limiter=limiter))
    command = ["score", source.name, "--yes"]
    assert cli.main(command, transport=service) == 130
    assert "Interrupted" in capsys.readouterr().err
    assert report(folder)["hold_reasons"] == {
        "no_abstract": 26,
        "conflicting_details": 4,
        "not_scored": 2969,
    }
    first = report(folder)["first_scored_at"]
    assert cli.main(command, transport=service) == 0
    output = capsys.readouterr().out
    assert "3,220 imported · 220 duplicates merged · 30 held" in output
    assert "2,969 to score. Estimated" in output and "2,969 / 2,969" in output
    assert sorted(service.scored) == list(range(1, 2971)) and service.fetches == 15
    assert len(read_csv(folder / "all-scores.csv")) == 3000
    mapping = read_csv(folder / "row-map.csv")
    assert len(mapping) == 3220 and mapping[-1] == {
        "source_row": "3221",
        "record_id": "220",
    }
    assert (
        cli.main(
            ["split", folder.name, "--cutoff", "0.12", "--complete-search", "yes"],
            transport=service,
        )
        == 0
    )
    assert capsys.readouterr().out == (
        "To screening 1,460 incl. 30 held · Left out 1,540\n"
        "Next: import for-screening.ris into your screening tool.\n"
    )
    details = report(folder)
    assert details["counts"] == {
        "rows": 3220,
        "unique": 3000,
        "duplicates": 220,
        "scored": 2970,
        "held": 30,
        "at_or_above": 1430,
        "below": 1540,
        "to_screen": 1460,
        "title_only_scored": 0,
        "unreadable": 0,
        "identified": 3220,
    }
    assert (
        details["cutoff"] == recipe.RECOMMENDED_CUTOFF
        and details["selected_by"] == "user"
    )
    assert (
        "chosen after testing" in details["methods"]
        and details["first_scored_at"] == first
    )
    assert "We used APICIUS RCT Filter (Jev 1.16.0, cutoff 0.12)" in details["methods"]
    assert details["reused"] == 1 and details["reused_original_dates"] == {"1": first}
    assert len(service.scored) == 2970
    assert service.titles == []
    for name, count in [
        ("for-screening", 1460),
        ("at-or-above", 1430),
        ("left-out", 1540),
        ("held", 30),
        ("all-scores", 3000),
    ]:
        assert len(read_csv(folder / f"{name}.csv")) == count
        assert len(parse((folder / f"{name}.ris").read_bytes()).rows) == count
    assert "Records to screen\t1460" in (folder / "prisma-counts.txt").read_text()
