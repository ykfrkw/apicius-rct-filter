"""Purpose: Import quoted CSV and TSV references without losing extra columns.
Inputs: Physical lines, header position and delimiter.
Outputs: Source rows with original JSON fields or line-specific diagnostics.
Depends: records, limits, identifiers, fields and Python standard library.
"""

import csv
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise

from ..identifiers import normalize_doi, normalize_pmid
from ..limits import Limits, TooDamaged
from ..records import SourceRow, Unreadable
from .fields import checked, year_from

_ALIASES = {
    "title": ("title", "articletitle", "documenttitle", "ti"),
    "abstract": ("abstract", "abstracttext", "summary", "ab"),
    "doi": ("doi", "digitalobjectidentifier", "articledoi"),
    "pmid": ("pmid", "pubmedid", "pubmedidentifier"),
    "year": ("year", "publicationyear", "pubyear", "publicationdate", "date"),
    "journal": ("journal", "journaltitle", "journalname", "source", "sourcetitle"),
    "authors": ("authors", "author", "authornames", "fullauthornames"),
}
_NAMES = {alias: name for name, aliases in _ALIASES.items() for alias in aliases}


@lru_cache(maxsize=1024)
def _name(header: str) -> str | None:
    return _NAMES.get(re.sub("[^a-z0-9]", "", header.lower()))


def detect_table(line: str, limits: Limits) -> str | None:
    delimiters = [symbol for symbol in ("\t", ",", ";") if symbol in line] or [","]
    for delimiter in delimiters:
        try:
            headers = next(csv.reader([line], delimiter=delimiter, strict=True))
        except (csv.Error, StopIteration):
            continue
        limits.spend(len(headers))
        if any(_name(header) for header in headers):
            return delimiter
    return None


def _reference(
    number: int, format: str, fields: dict[str, str]
) -> SourceRow | Unreadable:
    if any("\x00" in value for value in fields.values()):
        return Unreadable(number, "Invalid character encoding")
    values = {}
    for header, value in fields.items():
        if (name := _name(header)) and value.strip():
            values.setdefault(name, value)
    authors = tuple(
        author.strip()
        for author in values.get("authors", "").split(";")
        if author.strip()
    )
    return checked(
        SourceRow(
            number,
            format,
            values.get("title"),
            values.get("abstract"),
            year_from(values.get("year")),
            values.get("journal"),
            authors,
            normalize_doi(values.get("doi")),
            normalize_pmid(values.get("pmid")),
            json.dumps(fields, ensure_ascii=False),
        )
    )


def _resembles_row(values: list[str], headers: list[str], delimiter: str) -> bool:
    """Separate complete rows from prose that happens to contain delimiters."""
    if len(values) != len(headers) or not any(value.strip() for value in values):
        return False
    if delimiter == "\t":
        return True
    if any(value.startswith(" ") for value in values[1:]):
        return any(header.startswith(" ") for header in headers[1:])
    # A comma inside 1,000 does not separate columns.
    return not any(
        left[-1:].isdigit() and re.match(r"[0-9]{3}(?![0-9])", right)
        for left, right in pairwise(values)
    )


def _has_identifier(values: list[str], headers: list[str]) -> bool:
    normalizers = {"doi": normalize_doi, "pmid": normalize_pmid}
    return any(
        (normalizer := normalizers.get(_name(header))) and normalizer(value)
        for header, value in zip(headers, values, strict=True)
    )


def _opening_values(line: str, delimiter: str) -> list[str]:
    """Read the first line as if its last opening quote were a literal character."""
    values = next(csv.reader([line.rstrip("\r\n")], delimiter=delimiter), [""])
    return values[:-1] + values[-1].split(delimiter)


def _swallows_row(lines: list[str], headers: list[str], delimiter: str) -> bool:
    """Compare a multiline field with physical lines to find an unclosed quote."""
    if len(lines) < 2:
        return False
    rows_inside = []
    for line in lines[1:-1]:
        try:
            values = next(csv.reader([line], delimiter=delimiter, strict=True), [])
        except csv.Error:
            values = []
        resembles = _resembles_row(values, headers, delimiter)
        if resembles and (len(headers) > 3 or _has_identifier(values, headers)):
            return True
        rows_inside.append(resembles)
    if len(headers) < 2 or not all(rows_inside):
        return False
    # With few columns, wrapped prose can match one line. Require every line.
    opening = _opening_values(lines[0], delimiter)
    closing = lines[-1].rstrip("\r\n").split(delimiter)
    has_text = opening[-1].strip() and closing[-1].strip(' "')
    return bool(has_text) and all(
        _resembles_row(values, headers, delimiter) for values in (opening, closing)
    )


@dataclass(slots=True)
class _Source:
    """Hand physical lines to the reader and measure the row being read."""

    lines: list[str]
    limits: Limits
    position: int = 0
    length: int = 0

    def __iter__(self):
        return self

    def __next__(self) -> str:
        if self.position >= len(self.lines):
            raise StopIteration
        line = self.lines[self.position]
        self.position += 1
        self.length += len(line)
        # Quotes that never match up can make one row out of a whole file.
        if self.length > self.limits.record:
            raise TooDamaged()
        return line


def parse_table(
    lines: list[str], start: int, delimiter: str, limits: Limits
) -> Iterator[SourceRow | Unreadable]:
    format = "tsv" if delimiter == "\t" else "csv"
    source = _Source(lines, limits, start - 1)
    for number in range(1, start):
        if lines[number - 1].strip():
            yield Unreadable(number, "Unexpected text before header", False)
    reader = csv.reader(source, delimiter=delimiter, strict=True)
    headers = next(reader)
    if len(set(headers)) != len(headers):
        yield Unreadable(start, "Duplicate column name", False)
        return
    damaged_until = 0
    while True:
        number = start + reader.line_num
        problem = None
        source.length = 0
        try:
            values = next(reader)
        except StopIteration:
            return
        except csv.Error as error:
            problem = str(error)
        end = start + reader.line_num
        if not problem and _swallows_row(
            lines[number - 1 : end - 1], headers, delimiter
        ):
            problem = "Unclosed quotation mark"
        if not problem and values and len(headers) != len(values):
            problem = "Unexpected number of columns"
        if problem:
            # Reading a broken field again exposes its continuation lines.
            is_continuation = (
                number < damaged_until and delimiter not in lines[number - 1]
            )
            yield Unreadable(number, problem, not is_continuation)
            damaged_until = max(damaged_until, end)
            # An open quote can consume valid rows before or without failing.
            limits.spend(end - number + source.length // 100)
            source = _Source(lines, limits, number)
            start = number + 1
            reader = csv.reader(source, delimiter=delimiter, strict=True)
            continue
        if not values:
            continue
        if len(headers) == 1 and end - number > 2:
            yield Unreadable(number, "Possible unclosed quotation mark", False)
        yield _reference(number, format, dict(zip(headers, values, strict=True)))
