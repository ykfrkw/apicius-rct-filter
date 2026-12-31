"""Purpose: Enrich missing fields, regroup by resolved IDs and assess notices.
Inputs: Deduplicated references and optional transport, limiter and NCBI key.
Outputs: Original rows, per-field source names and notice checks by record ID.
Depends: sources, answers, deduplicate, comparison, notices, records and transport.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from itertools import batched
from threading import Event

from ..comparison import Effort, titles_match
from ..deduplicate import deduplicate
from ..notices import Notice, assess
from ..records import SourceRow, UniqueRecord
from ..transport import HttpsTransport, Transport
from .answers import Answers, Remembered
from .patience import Patience
from .sources import Match, RateLimiter, Sources

_LIMITER = RateLimiter()
_FIELDS = ("title", "abstract", "doi", "pmid")


@dataclass(frozen=True, slots=True)
class LookupResult:
    records: tuple[UniqueRecord, ...]
    provenance: dict[int, dict[str, str]]
    notices: dict[int, Notice]
    unavailable: dict[str, frozenset[int]] = field(
        default_factory=lambda: {"pubmed": frozenset(), "crossref": frozenset()}
    )
    # DOIs beyond `max_singles`. They also count as unavailable.
    left_out: int = 0


def _conflict(record: UniqueRecord, match: Match, effort: Effort) -> bool:
    return bool(
        (record.doi and match.doi and record.doi != match.doi)
        or (record.pmid and match.pmid and record.pmid != match.pmid)
        or (
            record.title
            and match.title
            and not titles_match(record.title, match.title, effort, resolving=True)
        )
    )


def _is_settled(record: UniqueRecord, pubmed: Match | None, effort: Effort) -> bool:
    """PubMed also reports retractions, so Crossref is left for what PubMed lacks.

    An article that does not match the record says nothing about it.
    """
    return bool(
        pubmed
        and not _conflict(record, pubmed, effort)
        and (record.title or pubmed.title)
        and (record.abstract or pubmed.abstract)
    )


def _fill(
    record: UniqueRecord,
    pubmed: Match | None,
    crossref: Match | None,
    effort: Effort,
) -> tuple[UniqueRecord, dict[str, str]]:
    current = record
    origins = {name: "input" for name in _FIELDS if getattr(record, name)}
    for source, match in (("pubmed", pubmed), ("crossref", crossref)):
        if not match:
            continue
        if _conflict(current, match, effort):
            return replace(record, hold_reason="conflicting_details"), {
                name: "input" for name in _FIELDS if getattr(record, name)
            }
        missing = {
            name: getattr(match, name)
            for name in _FIELDS
            if not getattr(current, name) and getattr(match, name)
        }
        origins.update(dict.fromkeys(missing, source))
        current = replace(current, **missing)
    if current.hold_reason == "no_abstract" and current.abstract:
        current = replace(current, hold_reason=None)
    return current, origins


def _regroup(
    records: dict[int, UniqueRecord],
    origins: dict[int, dict[str, str]],
    checks: dict[int, Notice],
    unavailable: dict[str, set[int]],
) -> LookupResult:
    # Proxy rows let E1 detect chains without modifying any original source fields.
    proxies = [
        SourceRow(
            item.id, "lookup", item.title, item.abstract, doi=item.doi, pmid=item.pmid
        )
        for item in records.values()
        if item.hold_reason != "conflicting_details"
    ]
    for group in deduplicate(proxies):
        first = group.rows[0].row
        if group.hold_reason == "conflicting_details":
            records[first] = replace(records[first], hold_reason="conflicting_details")
            continue
        if len(group.rows) == 1:
            continue
        members = [records[row.row] for row in group.rows]
        fields = {}
        sources = {}
        lines = {}
        for name in _FIELDS:
            providers = [item for item in members if getattr(item, name)]
            if not providers:
                continue
            # Input outranks a lookup even when the input was in a later record.
            provider = min(
                providers, key=lambda item: origins[item.id][name] != "input"
            )
            fields[name] = getattr(provider, name)
            sources[name] = origins[provider.id][name]
            if name in provider.provenance:
                lines[name] = provider.provenance[name]
        records[first] = replace(
            group,
            id=first,
            **fields,
            provenance=lines,
            rows=tuple(row for item in members for row in item.rows),
        )
        origins[first] = sources
        for item in members[1:]:
            other = checks.pop(item.id)
            checks[first] = assess(
                checks[first].pubmed or other.pubmed,
                checks[first].crossref or other.crossref,
            )
            for source, failures in unavailable.items():
                if item.id in failures:
                    failures.discard(item.id)
                    failures.add(first)
                if getattr(checks[first], source) is not None:
                    failures.discard(first)
            del records[item.id]
            del origins[item.id]
    return LookupResult(
        tuple(records.values()),
        origins,
        checks,
        {name: frozenset(ids) for name, ids in unavailable.items()},
    )


def _pubmed(
    items: tuple[UniqueRecord, ...],
    sources: Sources | Remembered,
    failures: set[int],
    finished: Callable[[int], None],
) -> dict[int, Match]:
    direct = {item.pmid: item for item in items if item.pmid}
    searches = {item.doi: item.id for item in items if item.doi and not item.pmid}
    candidates = {}
    identifiers = dict.fromkeys(direct)
    for group in batched((doi for doi in searches if '"' not in doi), 50):
        if sources.cancelled():
            break
        matches = sources.search(group)
        if matches is None:
            failures.update(searches[doi] for doi in group)
            continue
        identifiers.update(dict.fromkeys(matches))
        candidates.update(dict.fromkeys(group, matches))

    articles = {}
    unanswered = set()
    found = {}
    for group in batched(identifiers, 200):
        if sources.cancelled():
            break
        fetched = sources.fetch(group)
        if fetched is not None:
            articles.update(fetched)
        else:
            unanswered.update(group)
        completed = 0
        for pmid in group:
            if pmid not in direct:
                continue
            item = direct[pmid]
            match = articles.get(pmid)
            if match:
                found[item.id] = match
            elif fetched is None:
                failures.add(item.id)
            if not (item.doi or (match and match.doi)):
                completed += 1
        finished(completed)

    for doi, matches in candidates.items():
        # An incomplete fetch can hide a second PMID for the same DOI.
        if unanswered.intersection(matches):
            failures.add(searches[doi])
            continue
        exact = {
            pmid for pmid in matches if pmid in articles and articles[pmid].doi == doi
        }
        if len(exact) == 1:
            found[searches[doi]] = articles[exact.pop()]
    return found


def lookup(
    records: Iterable[UniqueRecord],
    transport: Transport | None = None,
    *,
    ncbi_key: str | None = None,
    limiter: RateLimiter = _LIMITER,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | Event | None = None,
    answers: Answers | None = None,
    max_singles: int | None = None,
    patience: Patience | None = None,
) -> LookupResult:
    """Check every identified record for notices, even when none of its fields is missing.

    Crossref takes most of the time, so it is asked only about records that PubMed
    does not have or did not answer about, whose details differ from those in
    PubMed, or that have no title or abstract after PubMed has answered.
    With `answers`, a lookup that was interrupted asks only what is still missing.
    `max_singles` limits the DOIs that need a request of their own.
    `patience` stops asking a service that only fails, and counts the rest as unavailable.
    """
    stop = cancelled.is_set if isinstance(cancelled, Event) else cancelled
    sources = Sources(
        transport or HttpsTransport(),
        limiter,
        ncbi_key,
        stop or (lambda: False),
        patience,
    )
    if answers is not None:
        sources = Remembered(sources, answers)
    items = tuple(records)
    eligible = tuple(
        item
        for item in items
        if item.hold_reason != "conflicting_details" and (item.doi or item.pmid)
    )
    done = 0

    def finished(count: int) -> None:
        nonlocal done
        done += count
        if progress and (count or not items):
            progress(done, len(items))

    finished(len(items) - len(eligible))
    unavailable = {"pubmed": set(), "crossref": set()}
    articles = _pubmed(eligible, sources, unavailable["pubmed"], finished)
    owners = defaultdict(list)
    settled = 0
    # Apart from the one below, so that asking less never changes how records are matched.
    settling = Effort()
    for item in eligible:
        match = articles.get(item.id)
        doi = item.doi or (match and match.doi)
        if not doi:
            continue
        if _is_settled(item, match, settling):
            settled += 1
        else:
            owners[doi].append(item.id)
    if settled:
        finished(settled)

    works = {}
    singles = [(doi,) for doi in owners if "," in doi]
    left_out = [] if max_singles is None else singles[max_singles:]
    batches = batched((doi for doi in owners if "," not in doi), 50)
    for group in (*batches, *singles[: len(singles) - len(left_out)]):
        if sources.cancelled():
            break
        fetched = sources.crossref(group)
        for doi in group:
            if fetched is None:
                unavailable["crossref"].update(owners[doi])
                continue
            # An answered request without this DOI cannot be cured by a retry.
            if doi not in fetched:
                continue
            for record_id in owners[doi]:
                works[record_id] = fetched[doi]
        finished(sum(len(owners[doi]) for doi in group))
    for (doi,) in left_out:
        unavailable["crossref"].update(owners[doi])
        finished(len(owners[doi]))

    enriched = {}
    origins = {}
    checks = {}
    effort = Effort()
    for record in items:
        pubmed = articles.get(record.id)
        crossref = works.get(record.id)
        enriched[record.id], origins[record.id] = _fill(
            record, pubmed, crossref, effort
        )
        checks[record.id] = assess(
            pubmed.evidence if pubmed else None, crossref.evidence if crossref else None
        )
    result = _regroup(enriched, origins, checks, unavailable)
    return replace(result, left_out=len(left_out))
