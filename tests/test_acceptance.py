"""Purpose: Exercise the published flow example and large-list time limit.
Inputs: Synthetic source files and precomputed scores.
Outputs: End-to-end accounting, export size and elapsed-time assertions.
Depends: engine modules and Python standard library.
"""

import csv
import io
from collections import Counter
from time import perf_counter

from rct_filter.counts import Counts, counts, prisma
from rct_filter.deduplicate import deduplicate
from rct_filter.exports import export_csv, export_ris
from rct_filter.parsers import parse
from rct_filter.split import split


def reference_file():
    lines = ["title,abstract,pmid"]
    lines.extend(f"Trial {number},Text,{number}" for number in range(1, 2971))
    lines.extend(f"Missing {number},,{number}" for number in range(2971, 2997))
    lines.extend(
        [
            "Title A,Text,2997",
            "Title B,Text,2997",
            "Title C,Text,2999",
            "Title D,Text,2999",
        ]
    )
    lines.extend(lines[1:221])
    return "\n".join(lines).encode()


def test_reference_flow():
    imported = parse(reference_file())
    assert not imported.unreadable
    records = deduplicate(imported.rows)
    assert Counter(record.hold_reason for record in records) == {
        None: 2970,
        "no_abstract": 26,
        "conflicting_details": 4,
    }
    scores = {
        record.id: 0.12 if record.id <= 1430 else 0.119999999999
        for record in records
        if not record.hold_reason
    }
    result = split(records, scores, 0.12)
    totals = counts(len(imported.rows), result)
    assert totals == Counts(3220, 220, 3000, 1430, 1540, 30)
    assert totals.scored == 2970
    flow = prisma(totals, "yes", result.cutoff)
    assert (flow.records_identified, flow.duplicates_removed) == (3220, 220)
    assert (flow.removed_by_automation, flow.records_to_screen) == (1540, 1460)
    screening = export_ris(result.for_screening, scores, "test")
    assert len(parse(screening.encode()).rows) == 1460
    unfiltered = split(records, scores, None)
    assert unfiltered.for_screening == records
    exported = export_csv(unfiltered.all_records, scores, "test")
    assert len(list(csv.DictReader(io.StringIO(exported)))) == 3000


def test_twenty_thousand_references():
    content = "".join(
        f"TY  - JOUR\nTI  - Trial {number % 15000}\nAB  - Abstract\n"
        f"DO  - 10.1234/trial{number % 15000}\nER  -\n"
        for number in range(20000)
    ).encode()
    start = perf_counter()
    imported = parse(content)
    records = deduplicate(imported.rows)
    elapsed = perf_counter() - start
    assert not imported.unreadable
    assert len(imported.rows) == 20000
    assert len(records) == 15000
    assert sum(len(record.rows) for record in records) == 20000
    assert elapsed < 10
