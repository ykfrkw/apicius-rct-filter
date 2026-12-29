"""Purpose: Detect reference encodings and formats without network access.
Inputs: File contents, an optional filename hint and limits on the cost.
Outputs: ParseResult with readable references and physical line diagnostics.
Depends: records, limits, identifiers, listed, tagged, tabular and Python standard library.
"""

import codecs
import re
from collections.abc import Iterator
from sys import getsizeof

from ..identifiers import normalize_doi, normalize_pmid
from ..limits import Limits, TooDamaged
from ..records import ParseResult, SourceRow, Unreadable
from .listed import is_pubmed_text, parse_identifiers, parse_pubmed_text
from .tabular import detect_table, parse_table
from .tagged import NBIB_TAG, RIS_TAG, parse_tagged

_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")


def _split(content: bytes, limits: Limits) -> list[str]:
    """Decode line by line, so that one wide character does not widen the whole file."""
    if (text := _utf_16(content)) is not None:
        ends = text.count("\n") + text.count("\r") - text.count("\r\n")
        limits.take_lines(ends)
        lines = _LINE.findall(text)
        limits.check_record(max(map(len, lines), default=0))
        limits.keep(sum(map(getsizeof, lines)))
        return lines
    ends = content.count(b"\n") + content.count(b"\r") - content.count(b"\r\n")
    limits.take_lines(ends)
    has_mark = content.startswith(codecs.BOM_UTF8)
    encoded = content.removeprefix(codecs.BOM_UTF8).splitlines(keepends=True)
    limits.check_record(max(map(len, encoded), default=0))
    lines = []
    for line in encoded:
        try:
            lines.append(line.decode("utf-8"))
        except UnicodeDecodeError:
            # One damaged line must not corrupt UTF-8 text in neighboring references.
            encoding = "utf-8" if has_mark else "cp1252"
            lines.append(line.decode(encoding, errors="replace"))
    limits.keep(sum(map(getsizeof, lines)))
    return lines


def _utf_16(content: bytes) -> str | None:
    if content.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE)):
        return content.decode("utf-16", errors="replace")
    if content.startswith(codecs.BOM_UTF8):
        return None
    for offset, encoding in ((1, "utf-16-le"), (0, "utf-16-be")):
        sample = content[offset:512:2]
        if sample and sample.count(0) > len(sample) / 2:
            return content.decode(encoding, errors="replace")
    return None


def _read(
    lines: list[str], filename: str | None, limits: Limits
) -> Iterator[SourceRow | Unreadable]:
    extension = (filename or "").lower().rpartition(".")[2]
    if is_pubmed_text(lines):
        return parse_pubmed_text(lines, limits)
    searched = 0
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        if match := NBIB_TAG.match(line):
            if match[1] in {"PMID", "FAU", "LID", "AID"} or extension in {
                "nbib",
                "medline",
            }:
                return parse_tagged(lines, "nbib", limits)
            if RIS_TAG.match(line):
                return parse_tagged(lines, "ris", limits)
        if normalize_pmid(line) or normalize_doi(line):
            break
        if delimiter := detect_table(line, limits):
            return parse_table(lines, number, delimiter, limits)
        # Every line before a header counts as unreadable text.
        searched += 1
        limits.check_rows(searched)
    if extension in {"ris", "nbib"}:
        return parse_tagged(lines, extension, limits)
    return parse_identifiers(lines, limits=limits)


def parse(
    content: bytes, filename: str | None = None, limits: Limits | None = None
) -> ParseResult:
    """Parse a file or pasted list, keeping valid neighbors of bad references."""
    limits = limits or Limits()
    lines = _split(content, limits)
    rows = []
    unreadable = []
    try:
        for item in _read(lines, filename, limits):
            if isinstance(item, Unreadable):
                unreadable.append(item)
            else:
                texts = filter(None, (item.raw, item.title, item.abstract))
                # A short string takes about 60 bytes besides its characters.
                limits.keep(sum(map(getsizeof, texts)) + 60 * len(item.authors))
                rows.append(item)
            limits.check_rows(len(rows) + len(unreadable))
    except TooDamaged:
        raise TooDamaged(tuple(unreadable)) from None
    limits.finish_file(len(rows) + len(unreadable))
    return ParseResult(tuple(rows), tuple(unreadable), len(lines))
