"""Purpose: Test the reader of the thrombectomy dataset with made-up records.
Inputs:  temporary files.  Outputs: test results.  Depends: pytest and validation/scripts."""
import csv
import hashlib
import sys
import zipfile
from pathlib import Path

import pytest

VALIDATION = Path(__file__).resolve().parent.parent / "validation"
sys.path.insert(0, str(VALIDATION / "scripts"))
import paired
import thrombectomy

WORKBOOK = b"made-up workbook"


@pytest.fixture
def known_workbook(monkeypatch):
    monkeypatch.setattr(thrombectomy, "WORKBOOK_SHA256", hashlib.sha256(WORKBOOK).hexdigest())


def zipped(folder, name, content):
    path = folder / "download.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(name, content)
    return path


def test_workbook_is_read_from_a_zip_file_or_on_its_own(tmp_path, known_workbook):
    alone = tmp_path / "Final_evaluation.xlsx"
    alone.write_bytes(WORKBOOK)
    assert thrombectomy.workbook_bytes(alone) == WORKBOOK
    assert thrombectomy.workbook_bytes(zipped(tmp_path, "data/Final_evaluation.xlsx", WORKBOOK)) == WORKBOOK


def test_another_version_is_refused(tmp_path, known_workbook):
    with pytest.raises(SystemExit, match="version"):
        thrombectomy.workbook_bytes(zipped(tmp_path, "Final_evaluation.xlsx", b"changed"))


def test_only_protocols_labeled_as_rct_are_relabeled():
    records = [{"distributor_row": str(number), "pmid": pmid} for number, pmid in enumerate(["1", "2", "3", "37740419"], 2)]
    given = {2: ("A trial: study protocol", True, True), 3: ("A trial", True, False), 4: ("A review protocol", False, True), 5: ("A trial", True, True)}
    rows = thrombectomy.labeled(records, given)
    assert [r["corrected_rct"] for r in rows] == ["0", "1", "0", "0"]
    assert [r["distributed_rct"] for r in rows] == ["1", "1", "0", "1"]
    assert [r["classifier"] for r in rows] == ["1", "0", "1", "1"]


def test_distributed_file_of_thrombectomy_has_no_labels_or_text():
    with (VALIDATION / "data" / "thrombectomy.csv").open(encoding="utf-8", newline="") as source:
        header = next(csv.reader(source))
    assert header == ["distributor_row", "pmid", "jev_1_16_0_score", "balanced", "high_sensitivity", "rct_tag", "medline"]


def test_paired_interval_is_symmetric_and_has_width_without_discordant_pairs():
    low, high = paired.tango_interval(9, 3, 44)
    assert paired.tango_interval(3, 9, 44) == pytest.approx((-high, -low), abs=1e-6)
    z_squared = 1.959963984540054**2
    bound = z_squared / (149 + z_squared)
    assert paired.tango_interval(0, 0, 149) == pytest.approx((-bound, bound), abs=1e-6)


def test_verdict_needs_enough_trials():
    assert paired.verdict((-0.01, 0.05), best_lower_limit=-0.03, is_more_specific=True) == "inconclusive"
    assert paired.verdict((-0.01, 0.05), best_lower_limit=-0.01, is_more_specific=True) == "at least as good"
    assert paired.verdict((-0.03, 0.05), best_lower_limit=-0.01, is_more_specific=True) == "criterion not met"
