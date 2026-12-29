"""Purpose: Read identifier lists and the PubMed Abstract text format.
Inputs: Physical lines containing DOI and PMID values, possibly within prose.
Outputs: Source rows, damaged identifiers and lines without a reference.
Depends: records, limits, identifiers and Python standard library.
"""

import re
from collections.abc import Iterator

from ..identifiers import normalize_doi, normalize_pmid
from ..limits import Limits
from ..records import SourceRow, Unreadable

_LABELLED_PMID = re.compile(r"\s*PMID\s*:\s*[0-9]", re.IGNORECASE)
_LABELLED_DOI = re.compile(r"\s*DOI\s*:\s*10\.", re.IGNORECASE)
_CITATION_DOI = re.compile(r"\bdoi\s*:\s*([^\s;]+)", re.IGNORECASE)
_HEADING = re.compile(r"\s*([0-9]{1,6})[.:]\s+\S*[^\W\d_]")
_ORDINAL = re.compile(
    r"^\s*[0-9]{1,5}[.)]\s+(?=(?:pmid|doi|https?)\s*:|10\.)", re.IGNORECASE
)
_WORD = re.compile(r"[^\W\d_]{2}")
_DIGITS = "0123456789"
_DIGIT = re.compile("[0-9]")
_TOKEN = re.compile(r"(?:(?:doi|pmid)\s*:\s*)?[^\s,;]+", re.IGNORECASE)
_INTENDED = re.compile(
    r"(?:(?:doi|pmid)\s*:|(?:https?://)?(?:dx\.)?doi\.org/|10\.[0-9]+/)", re.IGNORECASE
)


def is_pubmed_text(lines: list[str]) -> bool:
    first = next((line for line in lines if line.strip()), "")
    return bool(_HEADING.match(first)) and any(map(_LABELLED_PMID.match, lines))


def _has_prose(line: str, limits: Limits) -> bool:
    """Find a word that is neither an identifier nor the label of one."""
    if not _WORD.search(line):
        return False
    for match in _TOKEN.finditer(line):
        token = match[0]
        limits.spend(1)
        if _WORD.search(_INTENDED.sub("", token)) and (
            "\ufffd" in token or not (normalize_doi(token) or normalize_pmid(token))
        ):
            return True
    return False


def parse_identifiers(
    lines: list[str],
    start: int = 1,
    *,
    labelled_only: bool = False,
    limits: Limits,
) -> Iterator[SourceRow | Unreadable]:
    for number, original in enumerate(lines, start):
        line = _ORDINAL.sub("", original)
        if "\ufffd" not in line and (doi := normalize_doi(line)):
            yield SourceRow(number, "identifiers", doi=doi, raw=line.strip())
            continue
        has_prose = labelled_only or _has_prose(line, limits)
        if has_prose and not _DIGIT.search(line):
            if _TOKEN.search(line):
                yield Unreadable(number, "Text without a labelled DOI or PMID", False)
            continue
        has_tokens = has_other_text = has_long_number = is_read = False
        # One line can hold a whole list, so nothing is collected before it is yielded.
        for match in _TOKEN.finditer(line):
            token = match[0]
            has_tokens = True
            if not _DIGIT.search(token):
                has_other_text = True
                continue
            limits.spend(1)
            doi = normalize_doi(token)
            pmid = normalize_pmid(token)
            if "\ufffd" in token or not (doi or pmid):
                if has_prose and not _INTENDED.match(token):
                    has_other_text = True
                    continue
                is_read = True
                yield Unreadable(number, "Invalid DOI or PMID")
            elif has_prose and pmid and token[0] in _DIGITS:
                # Years, volumes and pages in citations also have the form of a PMID.
                has_long_number |= len(pmid) > 4
            else:
                is_read = True
                yield SourceRow(number, "identifiers", doi=doi, pmid=pmid, raw=token)
        is_unread = has_tokens and not is_read
        if (has_other_text and not has_prose) or has_long_number or is_unread:
            yield Unreadable(number, "Text without a labelled DOI or PMID", False)


def _articles(lines: list[str]) -> Iterator[tuple[int, list[str]]]:
    """Split at consecutive article numbers that follow a blank line."""
    start = next(index for index, line in enumerate(lines) if line.strip())
    expected = int(_HEADING.match(lines[start])[1]) + 1
    for index in range(start + 1, len(lines)):
        heading = _HEADING.match(lines[index])
        if heading and int(heading[1]) == expected and not lines[index - 1].strip():
            yield start, lines[start:index]
            start = index
            expected += 1
    yield start, lines[start:]


def _article(block: list[str], number: int) -> SourceRow | None:
    """Join identifiers only when all of them clearly describe one article."""
    pmid_lines = [i for i, line in enumerate(block) if _LABELLED_PMID.match(line)]
    if len(pmid_lines) != 1:
        return None
    first = last = pmid_lines[0]
    while first > 0 and block[first - 1].strip():
        first -= 1
    while last + 1 < len(block) and block[last + 1].strip():
        last += 1
    doi_lines = [i for i, line in enumerate(block) if _LABELLED_DOI.match(line)]
    if any(not first <= position <= last for position in doi_lines):
        return None
    citation_end = next(
        (i for i, line in enumerate(block) if not line.strip()), len(block)
    )
    texts = [block[i] for i in doi_lines]
    texts.append(" ".join(block[:citation_end]))
    values = {
        normalize_doi(value) for text in texts for value in _CITATION_DOI.findall(text)
    }
    pmid = normalize_pmid(_TOKEN.search(block[pmid_lines[0]])[0])
    if not pmid or len(values) > 1 or None in values:
        return None
    doi = next(iter(values), None)
    return SourceRow(number, "identifiers", doi=doi, pmid=pmid, raw="".join(block))


def parse_pubmed_text(
    lines: list[str], limits: Limits
) -> Iterator[SourceRow | Unreadable]:
    for index, block in _articles(lines):
        limits.check_record(sum(map(len, block)))
        article = _article(block, index + 1)
        items = parse_identifiers(block, index + 1, labelled_only=True, limits=limits)
        if not article:
            yield from items
            continue
        yield article
        for item in items:
            if not isinstance(item, SourceRow):
                continue
            is_same = item.doi == article.doi if item.doi else item.pmid == article.pmid
            if not is_same:
                yield Unreadable(item.row, "Identifier of a related article", False)
