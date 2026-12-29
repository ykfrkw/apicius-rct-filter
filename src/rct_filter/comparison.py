"""Purpose: Decide whether references sharing an identifier are the same report.
Inputs: Titles and abstracts as supplied by databases or bibliographic services.
Outputs: Conservative matches and abstracts without placeholder phrases.
Depends: markup, spelling and Python standard library.
"""

import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import combinations
from unicodedata import normalize

from .markup import count_markup, plain_text, title_key
from .spelling import unify

_PLACEHOLDERS = frozenset(
    {
        "",
        "na",
        "nan",
        "none",
        "null",
        "notavailable",
        "notapplicable",
        "noabstract",
        "noabstractavailable",
        "noabstractisavailable",
        "noabstractavailableforthisarticle",
        "noabstractisavailableforthisarticle",
        "noabstractprovided",
        "noabstractfound",
        "abstractnotavailable",
        "abstractisnotavailable",
        "abstractunavailable",
        "abstractnotprovided",
        "thisarticlehasnoabstract",
        "抄録なし",
        "抄録無し",
        "抄録はありません",
        "抄録がありません",
        "要旨なし",
        "要旨無し",
        "要旨はありません",
        "要約なし",
        "要約はありません",
    }
)
_LINK_WORDS = frozenset({"a", "an", "the", "and"})
# These words in only one subtitle suggest a companion publication.
_COMPANION_WORDS = frozenset(
    {
        "protocol",
        "follow",
        "followup",
        "extension",
        "erratum",
        "corrigendum",
        "correction",
        "comment",
        "commentary",
        "reply",
        "part",
        "secondary",
        "interim",
        "subgroup",
        "hoc",
        "posthoc",
    }
)
_SUBTITLE = re.compile(r"\s*(?:[:;.?!(\[|~〜–—]|-\s|(?<=\s)-)")
_MINIMUM_PREFIX = 20
_MAXIMUM_TITLE = 2000
_MAXIMUM_PLACEHOLDER = 2000
_MARKUP_STEPS = 60
# More variants under one identifier are suspicious and would make pairs costly.
_MAXIMUM_VARIANTS = 10


# Grouping and pairwise checks need the same text in quick succession.
@lru_cache(maxsize=32)
def _folded(value: str) -> str:
    text = plain_text(value)
    folded = normalize("NFKC", text)
    # Some single characters stand for whole phrases. References do not consist of them.
    if len(folded) > 3 * len(text) + 100:
        folded = text
    return unify(folded.casefold())


class _Exhausted(Exception):
    pass


@dataclass(slots=True)
class Effort:
    """Limit the slow comparisons of one grouping, in steps of about 60 ns.

    Titles made of one repeated word, or text made of tags, take many milliseconds
    each, and a file can hold thousands. References sharing an identifier count as
    conflicting once this is used up. Ordinary files use a small part of it.
    """

    remaining: int = 50_000_000

    def spend(self, steps: int) -> None:
        self.remaining -= steps
        if self.remaining < 0:
            raise _Exhausted()


class _Matcher(SequenceMatcher):
    def __init__(self, first, second, effort: Effort):
        self.effort = effort
        super().__init__(None, first, second, autojunk=False)
        counts = Counter(first)
        self.pairs = sum(counts[item] * len(at) for item, at in self.b2j.items())

    def find_longest_match(self, alo=0, ahi=None, blo=0, bhi=None):
        last = len(self.a) if ahi is None else ahi
        end = len(self.b) if bhi is None else bhi
        self.effort.spend(min(self.pairs, (last - alo) * (end - blo)) + last - alo)
        return super().find_longest_match(alo, ahi, blo, bhi)


@lru_cache(maxsize=32)
def _key(folded: str) -> str:
    return re.sub(r"[\W_]+", "", folded)


@lru_cache(maxsize=32)
def _numbers(folded: str) -> list[str]:
    text = re.sub(r"(?<=\d)[·∙⋅](?=\d)", ".", folded)
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"(^|[\s=<>(\[])\.(?=\d)", r"\g<1>0.", text)
    return re.findall(r"\d+(?:\.\d+)*", text)


def real_abstract(value: str | None) -> str | None:
    """Drop an abstract only when a placeholder phrase is its entire text."""
    if not value or not value.strip():
        return None
    if len(value) > _MAXIMUM_PLACEHOLDER or count_markup(value) > 20:
        return value
    key = title_key(value)
    unlabelled = key.removeprefix("abstract") or key
    return None if {key, unlabelled} & _PLACEHOLDERS else value


def _same_wording(first: str, second: str) -> bool:
    if first == second:
        return True
    shorter, longer = sorted((first, second), key=len)
    # A prefix can negate a word, as in ineffective or asymptomatic.
    if len(shorter) < 5 or longer.endswith(shorter):
        return False
    start = 0
    while start < len(shorter) and shorter[start] == longer[start]:
        start += 1
    shorter, longer = shorter[start:], longer[start:]
    while shorter and shorter[-1] == longer[-1]:
        shorter, longer = shorter[:-1], longer[:-1]
    return len(longer) <= 1 or {shorter, longer} == {"er", "re"}


def _same_words(first: str, second: str, effort: Effort) -> bool:
    words = [
        [word for word in re.findall(r"[^\W_]+", text) if word not in _LINK_WORDS]
        for text in (first, second)
    ]
    return all(
        operation == "equal"
        or _same_wording("".join(words[0][a:b]), "".join(words[1][c:d]))
        for operation, a, b, c, d in _Matcher(*words, effort).get_opcodes()
    )


def _subtitle(folded: str, length: int) -> str | None:
    """Return text following a title only when punctuation marks the boundary."""
    seen = 0
    for position, character in enumerate(folded):
        seen += character.isalnum()
        if seen == length:
            boundary = _SUBTITLE.match(folded, position + 1)
            return folded[boundary.end() :] if boundary else None
    return None


def titles_match(
    first: str, second: str, effort: Effort, *, resolving: bool = False
) -> bool:
    """Match one report. Resolving accepts services that omit entire subtitles."""
    try:
        effort.spend(_MARKUP_STEPS * (count_markup(first) + count_markup(second)))
        return _titles_match(first, second, effort, resolving)
    except _Exhausted:
        return False


def _titles_match(first: str, second: str, effort: Effort, resolving: bool) -> bool:
    folded = sorted((_folded(first), _folded(second)), key=lambda text: len(_key(text)))
    shorter, longer = map(_key, folded)
    if not shorter:
        return folded[0] == folded[1]
    is_prefix = len(shorter) >= _MINIMUM_PREFIX and longer.startswith(shorter)
    if resolving and is_prefix:
        return True
    if _numbers(folded[0]) != _numbers(folded[1]):
        return False
    # Spelling rules depend on word boundaries, which punctuation can move.
    if shorter == longer or title_key(first) == title_key(second):
        return True
    if is_prefix:
        subtitle = _subtitle(folded[1], len(shorter))
        if subtitle is not None:
            return _COMPANION_WORDS.isdisjoint(re.findall(r"[^\W_]+", subtitle))
    if len(longer) > _MAXIMUM_TITLE:
        return False
    likeness = _Matcher(shorter, longer, effort)
    if likeness.real_quick_ratio() < 0.9 or likeness.quick_ratio() < 0.9:
        return False
    return _same_words(*folded, effort) and likeness.ratio() >= 0.9


@lru_cache(maxsize=32)
def _tokens(folded: str) -> Counter[str]:
    tokens = Counter()
    for word in re.findall(r"[^\W\d_]+", folded):
        if max(word) < "\u3040":
            tokens[word] += 1
            continue
        # Japanese and Chinese do not separate words with spaces.
        tokens.update(word[index : index + 2] for index in range(len(word)))
    return tokens


def _contained(first: Counter[str], second: Counter[str], share: float) -> bool:
    smaller = min(first.total(), second.total())
    return (first & second).total() >= share * smaller


def abstracts_match(first: str, second: str) -> bool:
    """Accept truncation and added labels, but not different findings."""
    texts = _folded(first), _folded(second)
    shorter, longer = sorted(map(_key, texts), key=len)
    if shorter == longer or (len(shorter) >= _MINIMUM_PREFIX and shorter in longer):
        return True
    return _contained(*map(_tokens, texts), 0.8) and _contained(
        *(Counter(_numbers(text)) for text in texts), 0.9
    )


def all_match(
    values: Iterable[str], matches: Callable[[str, str], bool], effort: Effort
) -> bool:
    """Compare every distinct pair because similarity is not transitive."""
    variants = {}
    distinct = dict.fromkeys(values)
    if len(distinct) < 2:
        return True
    for value in distinct:
        try:
            effort.spend(_MARKUP_STEPS * count_markup(value))
        except _Exhausted:
            return False
        folded = _folded(value)
        key = _key(folded) or folded
        variants.setdefault((key, tuple(_numbers(folded))), value)
        if len(variants) > _MAXIMUM_VARIANTS:
            return False
    return all(matches(*pair) for pair in combinations(variants.values(), 2))
