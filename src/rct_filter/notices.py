"""Purpose: Separate updates to an article from notices issued by that article.
Inputs: PubMed article elements and Crossref work metadata.
Outputs: Directional evidence, grouped status and unavailable sources.
Depends: Python standard library.
"""

from dataclasses import dataclass
from typing import Literal
from xml.etree.ElementTree import Element

type Status = Literal[
    "retracted",
    "concern",
    "corrected",
    "reinstated",
    "none_found",
    "not_checked",
    "conflicting",
]


@dataclass(frozen=True, slots=True)
class Evidence:
    affected: tuple[str, ...] = ()
    issued: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Notice:
    status: Status
    unchecked: tuple[str, ...]
    pubmed: Evidence | None
    crossref: Evidence | None


_RELATIONS = {
    "retraction": "retracted",
    "withdrawal": "retracted",
    "removal": "retracted",
    "expressionofconcern": "concern",
    "erratum": "corrected",
    "correction": "corrected",
    "corrigendum": "corrected",
    "correctedandrepublished": "corrected",
    "reinstatement": "reinstated",
}
_TYPES = {
    "retracted publication": "retracted",
    "corrected and republished article": "corrected",
}
_NOTICE_TYPES = {
    "retraction of publication": "retracted",
    "published erratum": "corrected",
    "expression of concern": "concern",
}


def pubmed_evidence(article: Element) -> Evidence:
    affected, issued = set(), set()
    for link in article.iter("CommentsCorrections"):
        relation = link.get("RefType", "").lower()
        for suffix, target in (
            ("in", affected),
            ("of", issued),
            ("for", issued),
            ("from", issued),
        ):
            if relation.endswith(suffix):
                kind = _RELATIONS.get(relation.removesuffix(suffix))
                if kind:
                    target.add(kind)
                break
    for publication in article.iter("PublicationType"):
        name = (publication.text or "").strip().lower()
        if name in _TYPES:
            affected.add(_TYPES[name])
        if name in _NOTICE_TYPES:
            issued.add(_NOTICE_TYPES[name])
    return Evidence(tuple(sorted(affected)), tuple(sorted(issued)))


def crossref_evidence(work: dict) -> Evidence:
    def relations(field: str) -> tuple[str, ...]:
        values = work.get(field, [])
        if not isinstance(values, list):
            raise TypeError("Invalid update list")
        found = set()
        for update in values:
            if not isinstance(update, dict) or not isinstance(update.get("type"), str):
                raise TypeError("Invalid update")
            name = "".join(
                character for character in update["type"].lower() if character.isalpha()
            )
            if name in _RELATIONS:
                found.add(_RELATIONS[name])
        return tuple(sorted(found))

    return Evidence(relations("updated-by"), relations("update-to"))


def assess(pubmed: Evidence | None, crossref: Evidence | None) -> Notice:
    sources = {"pubmed": pubmed, "crossref": crossref}
    missing = tuple(name for name, evidence in sources.items() if evidence is None)
    flags = {
        flag for evidence in sources.values() if evidence for flag in evidence.affected
    }
    if len(missing) == 2:
        status = "not_checked"
    elif not flags:
        status = "none_found"
    elif {"retracted", "reinstated"} <= flags:
        status = "conflicting"
    else:
        status = next(
            flag
            for flag in ("retracted", "concern", "corrected", "reinstated")
            if flag in flags
        )
    return Notice(status, missing, pubmed, crossref)
