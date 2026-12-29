"""Purpose: Normalize reference identifiers without resolving them.
Inputs: DOI and PubMed identifiers, labels or resolver URLs.
Outputs: Lowercase DOIs or PMID digit strings, or None for invalid values.
Depends: Python standard library.
"""

import re

_DOI_PREFIX = re.compile(
    r"^(?:doi\s*:\s*)?(?:(?:https?://)?(?:dx\.)?doi\.org/)?", re.IGNORECASE
)
_PMID_PREFIX = re.compile(
    r"^(?:pmid(?:\s*:)?\s*|pubmed\s*(?:id\s*)?:\s*|"
    r"(?:https?://)?(?:pubmed\.ncbi\.nlm\.nih\.gov/|"
    r"(?:www\.)?ncbi\.nlm\.nih\.gov/pubmed/))",
    re.IGNORECASE,
)
_TRAILING = ".,;:!?。，、；：！？'\"”’"
# Whole lines are tested too. No identifier or address of one is this long.
_MAXIMUM_LENGTH = 4000
_PAIRS = {")": "(", "]": "[", "}": "{", ">": "<"}


def _clean(value: str) -> str:
    cleaned = value.strip().rstrip(_TRAILING)
    if len(cleaned) > _MAXIMUM_LENGTH:
        return ""
    # Parentheses can belong to a DOI suffix.
    excess = {
        end: cleaned.count(end) - cleaned.count(start) for end, start in _PAIRS.items()
    }
    end = len(cleaned)
    while end:
        character = cleaned[end - 1]
        if excess.get(character, 0) > 0:
            excess[character] -= 1
        elif character not in _TRAILING:
            break
        end -= 1
    return cleaned[:end]


def normalize_doi(value: str | None) -> str | None:
    if not value:
        return None
    candidate = _DOI_PREFIX.sub("", _clean(value), count=1).lower()
    if not re.fullmatch(r"10\.[0-9]{4,9}/[^\s\x00-\x1f\x7f]+", candidate):
        return None
    if re.search(r"10\.[0-9]+/", candidate[1:]):
        return None
    return candidate


def normalize_pmid(value: str | None) -> str | None:
    if not value:
        return None
    candidate = _clean(value)
    if "ncbi.nlm.nih.gov/" in candidate.lower():
        candidate = re.split(r"[?#]", candidate, maxsplit=1)[0].removesuffix("/")
    digits = _PMID_PREFIX.sub("", candidate, count=1)
    return digits if re.fullmatch(r"[0-9]{1,8}", digits) else None
