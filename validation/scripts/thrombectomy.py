"""Purpose: Read the labels of the thrombectomy dataset from your own download and join them to our results.
Inputs:  the distributor's zip file, or Final_evaluation.xlsx taken from it (https://doi.org/10.17632/2mnnrd7nwb.1,
         CC BY-NC 4.0); ../data/{scores,thrombectomy_rows,label_changes}.csv.
Outputs: rows in memory only. No title, abstract, label or classifier decision is written.
Depends: Python 3.12, openpyxl. No model is called."""
import hashlib
import io
import re
import zipfile
from pathlib import Path

from benchmark import DATA, THROMBECTOMY, read_csv, read_scores

ZIP_SHA256 = "cb6a0e40ee2cf33832cc632a293469b0b4c45bb5a1eb3665040dec6de0e63a5f"
WORKBOOK_SHA256 = "c737ebf87f5af5cf663ba8da1872decfbf35b67fc6e5b2790b3897eaa76dd3dc"
WORKBOOK_NAME = "Final_evaluation.xlsx"
# The rule of supplement section S3, applied to the records labeled as RCTs.
PROTOCOL_TITLE = re.compile(r"\bprotocol|\brationale\b|\bdesign of\b|\band design\b", re.IGNORECASE)
PROTOCOL_BY_ABSTRACT = "37740419"
# Other RCT-labeled records that the author judged not to report one randomized trial or its secondary analysis.
NOT_ONE_TRIAL = {
    "35169030": "pooled analysis of several trials",
    "39462241": "analysis of a cohort study",
}
RECORDS, LABELED_RCT, RELABELED = 2230, 147, 29


def workbook_bytes(path):
    """The distributed workbook, after checking that it is the version used in the study."""
    data = Path(path).read_bytes()
    is_zip_of_study = hashlib.sha256(data).hexdigest() == ZIP_SHA256
    if str(path).lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = [name for name in archive.namelist() if name.split("/")[-1] == WORKBOOK_NAME]
            if len(members) != 1:
                raise SystemExit(f"{path}: expected one {WORKBOOK_NAME} in the zip file, found {len(members)}")
            data = archive.read(members[0])
        if not is_zip_of_study:
            print(f"Note: the SHA-256 of {path} differs from that of the study's zip file. Checking the workbook in it.")
    if hashlib.sha256(data).hexdigest() != WORKBOOK_SHA256:
        raise SystemExit(f"{path} does not hold the version of {WORKBOOK_NAME} used in the study")
    return data


def distributed_rows(data):
    """{row number in the sheet: (title, is labeled RCT, the classifier keeps it)}. The header is row 1."""
    import openpyxl

    workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    values = list(workbook.worksheets[0].values)
    workbook.close()
    header = list(values[0])
    title, label, classifier = (header.index(name) for name in ("Title", "Gold_Standard", "Cochrane_decision"))
    return {number: (str(row[title] or ""), str(row[label]) == "1", str(row[classifier]) == "1") for number, row in enumerate(values[1:], 2)}


def is_protocol(pmid, title):
    return pmid == PROTOCOL_BY_ABSTRACT or bool(PROTOCOL_TITLE.search(title))


def labeled(records, given):
    """Our per-record results with the label as distributed and with protocols and the two records of NOT_ONE_TRIAL counted as non-RCT."""
    rows = []
    for record in records:
        title, is_rct, is_kept_by_classifier = given[int(record["distributor_row"])]
        is_relabeled = is_rct and (record["pmid"] in NOT_ONE_TRIAL or is_protocol(record["pmid"], title))
        rows.append({**record, "cohort": THROMBECTOMY, "distributed_rct": str(int(is_rct)), "corrected_rct": str(int(is_rct and not is_relabeled)),
                     "classifier": str(int(is_kept_by_classifier)), "has_protocol_title": bool(PROTOCOL_TITLE.search(title))})
    return rows


def our_results():
    """Our per-record results with the row number of each record in the distributor's file."""
    scored = {r["pmid"]: r for r in read_scores(THROMBECTOMY)}
    return [{**scored[r["pmid"]], **r} for r in read_csv(DATA / "thrombectomy_rows.csv")]


def thrombectomy_rows(path):
    """The records of the main analysis."""
    rows = labeled(our_results(), distributed_rows(workbook_bytes(path)))
    found = tuple(sum(r[column] == "1" for r in rows) for column in ("distributed_rct", "corrected_rct"))
    if (len(rows), *found) != (RECORDS, LABELED_RCT, LABELED_RCT - RELABELED):
        raise SystemExit(f"Expected {RECORDS} records with {LABELED_RCT} and {LABELED_RCT - RELABELED} RCT reports, found {len(rows)} with {found}")
    listed = {r["pmid"] for r in read_csv(DATA / "label_changes.csv") if r["dataset"] == THROMBECTOMY}
    if {r["pmid"] for r in rows if r["distributed_rct"] != r["corrected_rct"]} != listed:
        raise SystemExit("The relabeled thrombectomy records differ from those in label_changes.csv")
    return rows
