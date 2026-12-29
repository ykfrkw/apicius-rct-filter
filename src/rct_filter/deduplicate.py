"""Purpose: Group exact identifier matches and isolate inconsistent groups.
Inputs: Readable source rows in input order.
Outputs: Unique records retaining all sources and field origins.
Depends: records, comparison and identifiers.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import replace
from functools import partial

from .comparison import (
    Effort,
    abstracts_match,
    all_match,
    real_abstract,
    titles_match,
)
from .identifiers import normalize_doi, normalize_pmid
from .records import HoldReason, SourceRow, UniqueRecord


def _components(rows: list[SourceRow]) -> dict[int, list[int]]:
    parents = list(range(len(rows)))
    owners: dict[str, int] = {}

    def root(position: int) -> int:
        while parents[position] != position:
            parents[position] = parents[parents[position]]
            position = parents[position]
        return position

    for position, row in enumerate(rows):
        for identifier in (row.doi, row.pmid):
            if not identifier:
                continue
            first = owners.setdefault(identifier, position)
            parents[root(position)] = root(first)

    groups = defaultdict(list)
    for position in range(len(rows)):
        groups[root(position)].append(position)
    return groups


def _conflicts(group: tuple[SourceRow, ...], effort: Effort) -> bool:
    if len(group) == 1:
        return False
    titles = (row.title for row in group if row.title and row.title.strip())
    abstracts = {row.abstract for row in group}
    return (
        len({row.doi for row in group if row.doi}) > 1
        or len({row.pmid for row in group if row.pmid}) > 1
        or not all_match(titles, partial(titles_match, effort=effort), effort)
        or not all_match(filter(real_abstract, abstracts), abstracts_match, effort)
    )


def _record(
    position: int, group: tuple[SourceRow, ...], conflict: bool
) -> UniqueRecord:
    origins: dict[str, int] = {}

    def first(field: str) -> str | None:
        for row in group:
            value = getattr(row, field)
            if field == "abstract":
                value = real_abstract(value)
            if value and value.strip():
                origins[field] = row.row
                return value
        return None

    title = first("title")
    abstract = first("abstract")
    reason: HoldReason | None = None
    if conflict:
        reason = "conflicting_details"
    elif not abstract:
        reason = "no_abstract"
    return UniqueRecord(
        position + 1,
        group,
        title,
        abstract,
        first("doi"),
        first("pmid"),
        reason,
        origins,
    )


def deduplicate(rows: Iterable[SourceRow]) -> tuple[UniqueRecord, ...]:
    sources = [
        replace(row, doi=normalize_doi(row.doi), pmid=normalize_pmid(row.pmid))
        for row in rows
    ]
    records: dict[int, UniqueRecord] = {}
    effort = Effort()
    for positions in _components(sources).values():
        group = tuple(sources[position] for position in positions)
        if _conflicts(group, effort):
            # A bridge can invalidate earlier matches, including non-adjacent ones.
            for position in positions:
                records[position] = _record(position, (sources[position],), True)
            continue
        records[positions[0]] = _record(positions[0], group, False)
    return tuple(
        records[position] for position in range(len(sources)) if position in records
    )
