"""Purpose: Rebuild the reference labels on your computer from the original research datasets.
Inputs:  the source files listed in SOURCES (downloaded with --download, or placed in --source-dir);
         ../data/{scores,label_changes,audit_weights,study_type_teller_title_keys}.csv.
Outputs: one CSV with original and corrected labels, scores, filter decisions and weights. For local use only.
Depends: Python 3.12, openpyxl. No model is called.

Example: python reconstruct_reference.py --source-dir original_sources --download --out reference_local.csv
"""
import argparse
import csv
import hashlib
import json
import re
import unicodedata
import urllib.request
from collections import defaultdict
from pathlib import Path

import openpyxl
from benchmark import DATA, THROMBECTOMY, read_csv, read_scores

GITHUB = "https://raw.githubusercontent.com"
STUDY_TYPE_TELLER = (
    f"{GITHUB}/Ineichen-Group/StudyTypeTeller/dde3d518eb69c15bbc13586f6671a10bcdb1cb96"
    "/data/prodigy/annotated_output/final"
)
CREAT = f"{GITHUB}/RuringQinXuan/RCT_recognition_lightgbm/a13bffcdadea5fd41ad3077064f280098cb4db4e/data"
SEVEN_JOURNALS = f"{GITHUB}/windisch-paul/oncology_pipeline/741d7f85015d2e2170b8af1cce29a55720979440"
# File name: (address, accepted SHA-256). The seven-journal files are accepted in two versions with the same labels:
# the first is the GitHub copy, the second is Zenodo release 12737176 (https://doi.org/10.5281/zenodo.12737176).
SOURCES = {
    "full_enriched_dataset_2696.csv": (
        f"{STUDY_TYPE_TELLER}/full_enriched_dataset_2696.csv",
        ["8013115227b85c49ea43dcf14ab5cc60d4792d3e33da146c541d0fdaf67fe0a2"],
    ),
    "pubmed_expected.json": (
        f"{GITHUB}/ijmarshall/robotsearch/0afc42b8186ddaaca5a05c9024b99ec31f6bb05a/robotsearch/data/rct/pubmed_expected.json",
        ["4dfd6e5382b736d30f474807fb2d559821c7c1513fa6ef7a0a329cde97049627"],
    ),
    "CREAT_random.xlsx": (f"{CREAT}/CREAT_random.xlsx", ["f677c61927a7f4fbdc438ca008e1233b35f110cc5f1cd33b8d2e71aadc9f7ccf"]),
    "CREAT_cancer.xlsx": (f"{CREAT}/CREAT_cancer.xlsx", ["46dfa40164d96c7db82218e15fe2325bd273ce5ce96a43264b74382e040a7f22"]),
    "rct_oncology_train.csv": (
        f"{SEVEN_JOURNALS}/rct_oncology_train.csv",
        ["4d90bb413eef3b6f866ce6a6df66710506e06088599ffb3315caf677d147e5e5",
         "41efffcc1346f64e8f3d7c021fa79fc20c40624eead12c468cfe15774a7ef171"],
    ),
    "rct_oncology_test.csv": (
        f"{SEVEN_JOURNALS}/rct_oncology_test.csv",
        ["74f967411ad74c2d121ae3b1c2d34ba599c8baf2ce364b916b4a782852815749",
         "b9871ba861ab67394ef9f3ce6915d2764f7cbc889a30b583243f467bea29f68d"],
    ),
}
# Dataset in ../data/scores.csv: (records, original RCT labels, SHA-256 of the sorted "pmid,label" lines).
FROZEN_LABELS = {
    "StudyTypeTeller": (2547, 144, "efdeb7350b14f5b1264fffd40d2b0801acf7b9afe7ebffa374aa413855f56b3e"),
    "Clinical Hedges": (926, 431, "aa4232a82b5f1dafb7b37e7203bc9891706ba027633290532071b6a3107631cd"),
    "Seven journals": (892, 417, "222a20003006c10f743b1cd00e896f7cd3b5cdc8251698820d8b8e4e61bd19f5"),
    "CREAT random": (4995, 617, "b5cceaea6d32f27c121599d415faa92e5bd7fef0e708421df0128f509c47122b"),
    "CREAT cancer": (4459, 267, "a95c868099d158b6d86cbad608069953ce1d5c697695727e18fe22ab4ea1c709"),
}
STUDY_TYPES_RCT = {"Human-RCT-drug-intervention", "Human-RCT-non-drug-intervention"}
STUDY_TYPES_AMBIGUOUS = {"Clinical-study-protocol", "Human-RCT-non-intervention", ""}
COPIED_COLUMNS = ("jev_1_14_0_score", "jev_1_16_0_score", "balanced", "high_sensitivity")
CREAT_LABEL_COLUMN = 16
LABEL_NAMES = {"1": "RCT", "0": "non-RCT"}
FIRST_REVIEW_CHANGES, CONFIRMED_CHANGES = 139, 155


def fetch_sources(folder, may_download):
    folder.mkdir(parents=True, exist_ok=True)
    for name, (address, accepted) in SOURCES.items():
        path = folder / name
        if not path.exists() and may_download:
            with urllib.request.urlopen(address, timeout=75) as response:
                path.write_bytes(response.read())
        if not path.exists():
            raise SystemExit(f"Missing: {path}. Add --download, or save it from {address}")
        if hashlib.sha256(path.read_bytes()).hexdigest() not in accepted:
            raise SystemExit(f"{path} is not the version used in the study. Its source is {address}")


def plain_title(title):
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub("[^a-z0-9]+", " ", ascii_title).strip()


def title_key(title):
    return hashlib.sha256(plain_title(title).encode()).hexdigest()[:16]


def study_type_teller_labels(folder, records):
    """Match on PMID, or on the title where the source has no PMID."""
    known_pmids = {r["pmid"] for r in records}
    # Only titles that belong to exactly one of our records are listed.
    pmid_by_title_key = {r["title_key"]: r["pmid"] for r in read_csv(DATA / "study_type_teller_title_keys.csv")}
    labels = defaultdict(set)
    for row in read_csv(folder / "full_enriched_dataset_2696.csv"):
        pmid = row["pmid"] if row["pmid"].isdigit() else pmid_by_title_key.get(title_key(row["title"]))
        if pmid not in known_pmids:
            continue
        study_type = row["accepted_label"]
        labels[pmid].add("ambiguous" if study_type in STUDY_TYPES_AMBIGUOUS else str(int(study_type in STUDY_TYPES_RCT)))
    return labels


def hedges_labels(folder):
    labels = defaultdict(set)
    for groups in json.loads((folder / "pubmed_expected.json").read_text()).values():
        for reports in groups.values():
            for report in reports:
                labels[str(report["pmid"])].add(str(report["hedges_is_rct"]))
    return labels


def creat_labels(folder, name):
    workbook = openpyxl.load_workbook(folder / f"CREAT_{name}.xlsx", read_only=True, data_only=True)
    labels = defaultdict(set)
    for row in list(workbook["Sheet1"].values)[1:]:
        if row[CREAT_LABEL_COLUMN] in (0, 1):
            labels[str(row[0])].add(str(row[CREAT_LABEL_COLUMN]))
    workbook.close()
    return labels


def seven_journal_labels(folder, records):
    labels_by_doi = defaultdict(set)
    for part in ("train", "test"):
        for row in read_csv(folder / f"rct_oncology_{part}.csv"):
            labels_by_doi[row["doi"].strip().lower()].add(str(int("RCT" in row["accept"])))
    return {r["pmid"]: labels_by_doi[r["doi"].strip().lower()] for r in records}


def checked_labels(dataset, records, found):
    """One label for every record, identical to the labels used in the study."""
    record_count, rct_count, digest = FROZEN_LABELS[dataset]
    unclear = [r["pmid"] for r in records if found.get(r["pmid"]) not in ({"0"}, {"1"})]
    if unclear:
        raise SystemExit(f"{dataset}: no single source label for {len(unclear)} records, for example PMID {unclear[0]}")
    labels = {r["pmid"]: next(iter(found[r["pmid"]])) for r in records}
    lines = "".join(f"{pmid},{labels[pmid]}\n" for pmid in sorted(labels, key=int))
    is_same = hashlib.sha256(lines.encode()).hexdigest() == digest
    if not is_same or len(labels) != record_count or list(labels.values()).count("1") != rct_count:
        raise SystemExit(f"{dataset}: the rebuilt labels differ from those used in the study")
    print(f"{dataset}: {record_count:,} records, {rct_count} original RCT labels, same as in the study")
    return labels


def changed_labels(key, original, change):
    """The label after the first review only, and the final label."""
    if change is None:
        return original, original
    if change["label_before"] != LABEL_NAMES[original]:
        raise SystemExit(f"{key[0]}, PMID {key[1]}: label_changes.csv does not start from the source label")
    corrected = str(int(change["label_after"] == LABEL_NAMES["1"]))
    return (corrected if change["when"] == "first review" else original), corrected


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--download", action="store_true", help="fetch missing source files from their public addresses")
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    fetch_sources(arguments.source_dir, arguments.download)

    records = {dataset: read_scores(dataset) for dataset in FROZEN_LABELS}
    found = {
        "StudyTypeTeller": study_type_teller_labels(arguments.source_dir, records["StudyTypeTeller"]),
        "Clinical Hedges": hedges_labels(arguments.source_dir),
        "Seven journals": seven_journal_labels(arguments.source_dir, records["Seven journals"]),
        "CREAT random": creat_labels(arguments.source_dir, "random"),
        "CREAT cancer": creat_labels(arguments.source_dir, "cancer"),
    }
    # The thrombectomy rows of label_changes.csv are checked by thrombectomy.py, against your own download.
    changes_by_record = {(r["dataset"], r["pmid"]): r for r in read_csv(DATA / "label_changes.csv") if r["dataset"] != THROMBECTOMY}
    weights = {(r["cohort"], r["pmid"]): r for r in read_csv(DATA / "audit_weights.csv")}

    reference = []
    for dataset in FROZEN_LABELS:
        labels = checked_labels(dataset, records[dataset], found[dataset])
        for record in sorted(records[dataset], key=lambda r: int(r["pmid"])):
            key = (dataset, record["pmid"])
            original = labels[record["pmid"]]
            first_review, corrected = changed_labels(key, original, changes_by_record.get(key))
            weight = weights.get(key, {"sample_weight": "", "cohort_weight": ""})
            reference.append({
                "cohort": dataset, "pmid": record["pmid"], "original_rct": original, "corrected_rct": corrected,
                "first_review_rct": first_review,
                **{column: record[column] for column in COPIED_COLUMNS},
                "sample_weight": weight["sample_weight"], "cohort_weight": weight["cohort_weight"],
            })
    first_changes, changes = (sum(r["original_rct"] != r[column] for r in reference) for column in ("first_review_rct", "corrected_rct"))
    if (first_changes, changes) != (FIRST_REVIEW_CHANGES, CONFIRMED_CHANGES):
        raise SystemExit(f"Expected {FIRST_REVIEW_CHANGES} and {CONFIRMED_CHANGES} corrected labels, found {first_changes} and {changes}")
    with arguments.out.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(reference[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(reference)
    print(f"Wrote {len(reference):,} records with {changes} corrected labels. Keep this file on your computer.")


if __name__ == "__main__":
    main()
