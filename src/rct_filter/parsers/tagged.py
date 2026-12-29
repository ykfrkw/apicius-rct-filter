"""Purpose: Read RIS and PubMed records one reference at a time.
Inputs: Physical lines with their original line endings and a detected format.
Outputs: Source rows and line-specific diagnostics.
Depends: records, limits, identifiers, fields and Python standard library.
"""

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import replace

from ..identifiers import normalize_doi, normalize_pmid
from ..limits import Limits
from ..records import SourceRow, Unreadable
from .fields import checked, year_from

RIS_TAG = re.compile(r"^([A-Z][A-Z0-9])  -[ \t]?(.*)$")
NBIB_TAG = re.compile(r"^([A-Z][A-Z0-9]{1,3}) *- *(.*)$")
_PMID_IN_TEXT = re.compile(r"\bPMID(?:\s*:)?\s*([0-9]{1,8})\b", re.IGNORECASE)
_PUBMED = re.compile(r"\b(?:pubmed|medline|nlm)\b", re.IGNORECASE)
_DOI_SUFFIX = "[doi]"


def _ris_pmid(fields: dict[str, list[str]]) -> str | None:
    indexed = any(
        _PUBMED.search(value) for tag in ("DB", "DP") for value in fields.get(tag, ())
    )
    for tag in ("AN", "ID", "C1", "UR", "M1"):
        for value in fields.get(tag, ()):
            if match := _PMID_IN_TEXT.search(value):
                return match[1]
            if value[0].isdigit() and not (tag == "AN" and indexed):
                continue
            if identifier := normalize_pmid(value):
                return identifier
    return None


def _nbib_doi(fields: dict[str, list[str]]) -> str | None:
    for tag in ("LID", "AID"):
        for value in fields.get(tag, ()):
            if not value.lower().endswith(_DOI_SUFFIX):
                continue
            if identifier := normalize_doi(value[: -len(_DOI_SUFFIX)]):
                return identifier
    return None


def _reference(lines: list[str], start: int, format: str) -> SourceRow | Unreadable:
    is_ris = format == "ris"
    pattern = RIS_TAG if is_ris else NBIB_TAG
    fields: dict[str, list[str]] = defaultdict(list)
    tag = ""
    parts: list[str] = []

    def finish_field() -> None:
        value = " ".join(parts).strip()
        if value:
            fields[tag].append(value)

    for offset, line in enumerate(lines):
        if not line.strip():
            continue
        match = pattern.match(line.rstrip("\r\n"))
        if match:
            finish_field()
            tag = match[1]
            parts = [match[2].strip()]
        elif tag and (is_ris or line.startswith("     ")):
            parts.append(line.strip())
        else:
            return Unreadable(start + offset, "Invalid tagged field or continuation")
    finish_field()

    def first(*tags: str) -> str | None:
        return next((fields[key][0] for key in tags if fields.get(key)), None)

    if is_ris:
        title = first("TI", "T1", "CT", "BT")
        abstract = fields.get("AB") or fields.get("N2")
        date = first("PY", "Y1", "DA")
        journal = first("JO", "JF", "T2")
        authors = fields["AU"] or fields["A1"]
        doi = next(
            (result for value in fields["DO"] if (result := normalize_doi(value))), None
        )
        pmid = _ris_pmid(fields)
    else:
        title = first("TI")
        abstract = fields.get("AB")
        date = first("DP", "DEP")
        journal = first("JT", "TA")
        authors = fields["FAU"] or fields["AU"]
        doi = _nbib_doi(fields)
        pmid = normalize_pmid(first("PMID"))
    return checked(
        SourceRow(
            start,
            format,
            title,
            " ".join(abstract) if abstract else None,
            year_from(date),
            journal,
            tuple(authors),
            doi,
            pmid,
            "".join(lines),
        )
    )


def parse_tagged(
    lines: list[str], format: str, limits: Limits
) -> Iterator[SourceRow | Unreadable]:
    is_ris = format == "ris"
    pattern = RIS_TAG if is_ris else NBIB_TAG
    opening = "TY" if is_ris else "PMID"
    start = 1
    block: list[str] = []

    def finish() -> SourceRow | Unreadable:
        limits.check_record(sum(map(len, block)))
        result = _reference(block, start, format)
        opened = pattern.match(block[0].rstrip("\r\n"))
        if isinstance(result, Unreadable) and not (opened and opened[1] == opening):
            return replace(result, is_record=False)
        return result

    for number, line in enumerate(lines, 1):
        match = pattern.match(line.rstrip("\r\n"))
        tag = match[1] if match else None
        if block and (tag == opening or (not is_ris and not line.strip())):
            yield finish()
            block = []
        if not block:
            if not line.strip():
                continue
            if not tag or tag == "ER":
                yield Unreadable(number, "Expected a reference field", False)
                continue
            start = number
        block.append(line)
        if is_ris and tag == "ER":
            yield finish()
            block = []
    if block:
        yield finish()
