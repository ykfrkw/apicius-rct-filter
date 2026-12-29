"""Purpose: Export ordered selections while preserving sources and exact scores.
Inputs: Selected unique records, existing scores, title-only scores and model.
Outputs: RIS or spreadsheet-safe CSV text.
Depends: comparison, eligibility, records, parsers.tagged and Python standard library.
"""

import csv
import io
import json
import re
from collections.abc import Iterable, Iterator
from unicodedata import normalize

from .comparison import real_abstract
from .eligibility import has_abstract, is_title_only
from .parsers.tagged import RIS_TAG
from .records import Scores, SourceRow, UniqueRecord
from .split import score_for


def _single_line(value: str) -> str:
    return " ".join(value.splitlines())


def _ris_fields(source: SourceRow) -> Iterator[tuple[str, str]]:
    tag = ""
    parts = []
    for line in re.split(r"\r\n?|\n", source.raw):
        if match := RIS_TAG.match(line):
            if parts:
                yield tag, "\n".join(parts)
            tag = match[1]
            if tag == "ER":
                return
            parts = [line]
        elif parts and line:
            parts.append(line)
    if parts:
        yield tag, "\n".join(parts)


_TAGS = {
    "T1": "TI",
    "CT": "TI",
    "BT": "TI",
    "N2": "AB",
    "A1": "AU",
    "Y1": "PY",
    "DA": "PY",
    "JF": "JO",
    "T2": "JO",
}


def _generated_fields(source: SourceRow) -> Iterator[tuple[str, str]]:
    for tag, value in (
        ("TI", source.title),
        ("AB", source.abstract),
        ("PY", source.year),
        ("JO", source.journal),
        ("DO", source.doi),
    ):
        if value:
            yield tag, f"{tag}  - {_single_line(value)}"
    if source.pmid:
        yield "AN", f"AN  - PMID: {_single_line(source.pmid)}"
    for author in source.authors:
        yield "AU", f"AU  - {_single_line(author)}"


def _bibliography(record: UniqueRecord) -> Iterator[str]:
    seen = set()
    for source in record.rows:
        fields = (
            _ris_fields(source) if source.format == "ris" else _generated_fields(source)
        )
        current = set()
        for tag, field in fields:
            if (
                record.abstract
                and tag in {"AB", "N2"}
                and not real_abstract(source.abstract)
            ):
                # As AB, this phrase would hide the abstract found elsewhere.
                yield f"N1  - Original abstract field: {_single_line(field[6:])}"
                continue
            if not seen and not current and tag != "TY":
                yield "TY  - JOUR"
                seen.add("TY")
            kind = _TAGS.get(tag, tag)
            if kind not in seen:
                yield field
                current.add(kind)
        # Delay updating so all repetitions from the first provider survive.
        seen.update(current)
        if "TY" not in seen:
            yield "TY  - JOUR"
            seen.add("TY")
    for tag, value in (
        ("TI", record.title),
        ("AB", record.abstract),
        ("DO", record.doi),
    ):
        if value and tag not in seen:
            yield f"{tag}  - {_single_line(value)}"
    if record.pmid and not any(source.pmid for source in record.rows):
        yield f"AN  - PMID: {_single_line(record.pmid)}"


def _metadata(record: UniqueRecord, name: str):
    return next((getattr(row, name) for row in record.rows if getattr(row, name)), None)


def _title_score(record: UniqueRecord, title_scores: Scores | None) -> float | None:
    if not title_scores or not is_title_only(record):
        return None
    return title_scores.get(record.id)


def export_ris(
    records: Iterable[UniqueRecord],
    scores: Scores,
    model: str,
    title_scores: Scores | None = None,
) -> str:
    lines = []
    for record in records:
        lines.extend(_bibliography(record))
        score = score_for(record, scores)
        if score is not None:
            basis = "" if has_abstract(record) else "; from the title alone"
            lines.append(
                f"N1  - APICIUS RCT Filter score: {score}; "
                f"model: {_single_line(model)}{basis}"
            )
        else:
            reason = _single_line(record.hold_reason or "not_scored")
            lines.append(f"N1  - APICIUS RCT Filter held: {reason}")
        title_score = _title_score(record, title_scores)
        if title_score is not None:
            lines.append(
                f"N1  - APICIUS RCT Filter title-only reference score: {title_score} "
                f"(not used to select records); model: {_single_line(model)}"
            )
        lines.append("ER  -\n")
    return "\n".join(lines)


# Spreadsheets can skip invisible characters before evaluating a formula.
_LEADING_SPACE = re.compile(r"^[\s\x00-\x1f\u200b-\u200f\u2060\ufeff]+")


def _safe_cell(value: str | float | None) -> str:
    if value is None:
        return ""
    text = str(value)
    visible = _LEADING_SPACE.sub("", text)
    is_formula = normalize("NFKC", visible[:1]) in {"=", "+", "-", "@"}
    if is_formula or text.lstrip(" \n").startswith(("\t", "\r")):
        return "'" + text
    return text


def export_csv(
    records: Iterable[UniqueRecord],
    scores: Scores,
    model: str,
    title_scores: Scores | None = None,
) -> str:
    output = io.StringIO(newline="")
    # Without this mark, Excel misreads text outside the local code page.
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(
        (
            "id",
            "title",
            "abstract",
            "year",
            "journal",
            "authors",
            "doi",
            "pmid",
            "score",
            "model",
            "hold_reason",
            "title_only_score",
            "source_rows",
            "raw",
        )
    )
    for record in records:
        score = score_for(record, scores)
        title_score = _title_score(record, title_scores)
        is_scored = score is not None or title_score is not None
        fields = (
            record.id,
            record.title,
            record.abstract,
            _metadata(record, "year"),
            _metadata(record, "journal"),
            "; ".join(_metadata(record, "authors") or ()),
            record.doi,
            record.pmid,
            score,
            model if is_scored else None,
            (record.hold_reason or "not_scored") if score is None else None,
            title_score,
            ";".join(str(source.row) for source in record.rows),
            json.dumps([source.raw for source in record.rows], ensure_ascii=False),
        )
        writer.writerow(map(_safe_cell, fields))
    return output.getvalue()
