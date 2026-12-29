"""Purpose: Validate shared bibliographic fields before accepting a row.
Inputs: Source line, format, original text and extracted fields.
Outputs: Source row or a diagnostic tied to the original line.
Depends: records and Python standard library.
"""

import re

from ..records import SourceRow, Unreadable


def year_from(value: str | None) -> str | None:
    found = re.search(r"(?<![0-9])[0-9]{4}(?![0-9])", value or "")
    return found.group() if found else None


def checked(row: SourceRow) -> SourceRow | Unreadable:
    if "\ufffd" in row.raw or "\x00" in row.raw:
        return Unreadable(row.row, "Invalid character encoding")
    if not (row.title or row.abstract or row.doi or row.pmid):
        return Unreadable(row.row, "Missing title, abstract and valid identifier")
    return row
