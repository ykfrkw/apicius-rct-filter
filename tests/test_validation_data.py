"""Purpose: Check that the published validation data files agree with each other.
Inputs:  validation/data.  Outputs: test results.  Depends: pytest."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "validation" / "data"
SCORE_HEADER = ["dataset", "pmid", "doi", "jev_1_16_0_score", "jev_1_14_0_score", "balanced", "high_sensitivity", "rct_tag", "medline",
                "has_abstract"]


def rows_of(name):
    with (DATA / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def keys_of(rows):
    return [(r["dataset"], r["pmid"]) for r in rows]


def test_scores_hold_every_record_once_and_no_label_or_text():
    scores = rows_of("scores.csv")
    assert list(scores[0]) == SCORE_HEADER
    assert len(set(keys_of(scores))) == len(scores) == 16049
    assert sum(r["has_abstract"] == "0" for r in scores) == 652


def test_every_thrombectomy_record_has_a_row_number():
    rows = rows_of("thrombectomy_rows.csv")
    assert list(rows[0]) == ["distributor_row", "pmid"]
    assert sorted(r["pmid"] for r in rows) == sorted(r["pmid"] for r in rows_of("scores.csv") if r["dataset"] == "Thrombectomy")


def test_label_changes():
    changes = rows_of("label_changes.csv")
    assert set(keys_of(changes)) <= set(keys_of(rows_of("scores.csv")))
    assert len(set(keys_of(changes))) == len(changes) == 184
    assert Counter(r["when"] for r in changes) == {"first review": 139, "second look": 16, "after the results": 29}
    assert all({r["label_before"], r["label_after"]} == {"RCT", "non-RCT"} for r in changes)


def test_every_abstract_has_a_reuse_license():
    abstracts = rows_of("open_license_abstracts.csv")
    assert len(abstracts) == 2405
    assert set(keys_of(abstracts)) <= set(keys_of(rows_of("scores.csv")))
    assert all(r["title"] and r["abstract"] and r["abstract_license"] and r["abstract_license_evidence"] for r in abstracts)


def test_manifest_matches_the_files():
    listed = json.loads((DATA / "manifest.json").read_text())["files"]
    assert set(listed) == {p.name for p in DATA.iterdir()} - {"manifest.json"}
    for name, entry in listed.items():
        assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == entry["sha256"]
