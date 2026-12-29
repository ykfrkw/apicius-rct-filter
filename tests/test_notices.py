"""Purpose: Check which work a correction or retraction affects.
Inputs: Synthetic directional PubMed and Crossref evidence.
Outputs: Assertions for notice roles and partial source coverage.
Depends: pytest, notices and Python standard library.
"""

from xml.etree.ElementTree import fromstring

import pytest

from rct_filter.notices import assess, crossref_evidence, pubmed_evidence


@pytest.mark.parametrize(
    "relation, expected",
    [
        ("RetractionIn", "retracted"),
        ("ExpressionOfConcernIn", "concern"),
        ("ErratumIn", "corrected"),
        ("CorrectedandRepublishedIn", "corrected"),
    ],
)
def test_affected_article(relation, expected):
    evidence = pubmed_evidence(
        fromstring(f'<CommentsCorrections RefType="{relation}"/>')
    )
    assert assess(evidence, None).status == expected
    assert not evidence.issued


@pytest.mark.parametrize(
    "relation", ["RetractionOf", "ExpressionOfConcernFor", "ErratumFor"]
)
def test_notice_is_not_the_affected_article(relation):
    evidence = pubmed_evidence(
        fromstring(f'<CommentsCorrections RefType="{relation}"/>')
    )
    assert evidence.issued
    assert assess(evidence, None).status == "none_found"


def test_publication_type_and_conflicting_sources():
    original = pubmed_evidence(
        fromstring("<PublicationType>Retracted Publication</PublicationType>")
    )
    notice = pubmed_evidence(
        fromstring("<PublicationType>Retraction of Publication</PublicationType>")
    )
    assert assess(original, None).status == "retracted"
    assert notice.issued == ("retracted",)
    assert assess(notice, None).status == "none_found"
    restored = crossref_evidence({"updated-by": [{"type": "reinstatement"}]})
    assert assess(original, restored).status == "conflicting"


@pytest.mark.parametrize(
    "kind, expected",
    [
        ("retraction", "retracted"),
        ("expression_of_concern", "concern"),
        ("correction", "corrected"),
        ("reinstatement", "reinstated"),
    ],
)
def test_crossref_direction(kind, expected):
    update = [{"type": kind}]
    notice = crossref_evidence({"update-to": update})
    original = crossref_evidence({"updated-by": update})
    assert notice.issued == (expected,)
    assert assess(None, notice).status == "none_found"
    assert assess(None, original).status == expected
    assert assess(None, original).unchecked == ("pubmed",)


@pytest.mark.parametrize("kind", ["withdrawal", "removal", "retraction"])
def test_retraction_overrides_concern_and_correction(kind):
    updates = crossref_evidence(
        {"updated-by": [{"type": "correction"}, {"type": "expression-of-concern"}]}
    )
    assert assess(None, updates).status == "concern"
    removal = crossref_evidence({"updated-by": [{"type": kind}]})
    assert assess(removal, updates).status == "retracted"
