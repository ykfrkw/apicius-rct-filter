"""Purpose: Guard against losing a report that shares an identifier with another.
Inputs: Synthetic pairs with formatting, wording, number and abstract differences.
Outputs: Assertions on merging, holds, placeholder abstracts and elapsed time.
Depends: pytest, engine modules, test_lookup fixtures and Python standard library.
"""

from time import perf_counter

import pytest
from test_lookup import Script, article, work, xml

from rct_filter.deduplicate import deduplicate
from rct_filter.exports import export_csv, export_ris
from rct_filter.parsers import parse
from rct_filter.records import SourceRow

TITLE = "Zolpidem for chronic insomnia in adults"
ABSTRACT = (
    "We randomly assigned 120 adults with chronic insomnia to zolpidem 10 mg or "
    "placebo for 12 weeks. Sleep latency fell by 15.2 minutes with zolpidem."
)


def group(first, second):
    return deduplicate(
        SourceRow(number, "csv", doi="10.1234/a", **fields)
        for number, fields in enumerate((first, second), 1)
    )


@pytest.mark.parametrize(
    "first, second",
    [
        (TITLE, f"<b>{TITLE.upper()}</b>."),
        (TITLE, f"[{TITLE}]"),
        (TITLE, f"{TITLE}: a randomized controlled trial"),
        (TITLE, f"{TITLE} - a randomized controlled trial"),
        (f"{TITLE}: a randomised trial", f"{TITLE}: a randomized trial"),
        (f"{TITLE}: a multicentre trial", f"{TITLE}: the multicenter trial"),
        (f"{TITLE}: follow-up of 1,000 men", f"{TITLE}: followup of 1000 men"),
        (f"{TITLE} (0·5 mg)", f"{TITLE} (0.5 mg)"),
        (TITLE, None),
    ],
)
def test_formatting_spelling_and_subtitle_still_merge(first, second):
    assert len(group({"title": first}, {"title": second})) == 1
    assert len(group({"title": second}, {"title": first})) == 1


@pytest.mark.parametrize(
    "first, second",
    [
        (f"{TITLE}: results at 12 weeks", f"{TITLE}: results at 52 weeks"),
        (f"{TITLE}: part 1", f"{TITLE}: part 2"),
        (f"{TITLE}: part I", f"{TITLE}: part II"),
        (f"{TITLE}: results in men", f"{TITLE}: results in women"),
        (f"{TITLE} (1.5 mg)", f"{TITLE} (15 mg)"),
        (f"{TITLE}, 2-4 weeks", f"{TITLE}, 24 weeks"),
        (TITLE, f"{TITLE}: 52-week extension"),
        (TITLE, f"{TITLE}: study protocol"),
        (TITLE, f"{TITLE} with depression"),
        (TITLE, f"Erratum: {TITLE}"),
        (f"{TITLE}: effective treatment", f"{TITLE}: ineffective treatment"),
        (f"Prednisone and {TITLE}", f"Prednisolone and {TITLE}"),
        ("★", "☆"),
    ],
)
def test_possible_separate_reports_are_all_held(first, second):
    for pair in ((first, second), (second, first)):
        records = group(*({"title": title, "abstract": ABSTRACT} for title in pair))
        assert [record.hold_reason for record in records] == ["conflicting_details"] * 2
        assert [record.title for record in records] == list(pair)


@pytest.mark.parametrize(
    "other",
    [
        ABSTRACT.upper(),
        f"<p>{ABSTRACT}</p> Copyright 2020 Elsevier.",
        ABSTRACT[:90],
        ABSTRACT.replace("We randomly", "METHODS: We randomly"),
        "[No abstract available]",
        None,
    ],
)
def test_compatible_abstracts_merge(other):
    (record,) = group(
        {"title": TITLE, "abstract": other}, {"title": TITLE, "abstract": ABSTRACT}
    )
    assert record.hold_reason is None


@pytest.mark.parametrize("title", [TITLE, None])
@pytest.mark.parametrize(
    "other",
    [
        "We reviewed published studies of sleep restriction in children.",
        ABSTRACT.replace("12 weeks", "52 weeks").replace("15.2", "9.1"),
        "睡眠薬の効果を高齢者で調べた。",
    ],
)
def test_contradictory_abstracts_are_held(title, other):
    records = group(
        {"title": title, "abstract": ABSTRACT}, {"title": title, "abstract": other}
    )
    assert [record.hold_reason for record in records] == ["conflicting_details"] * 2


def test_japanese_abstracts_with_a_small_edit_merge():
    text = "慢性不眠症の成人を無作為に二群に分け、睡眠薬と偽薬の効果を比べた。"
    pair = [{"title": TITLE, "abstract": text + end} for end in ("改善した。", "改善")]
    assert len(group(*pair)) == 1


@pytest.mark.parametrize("varied", ["title", "abstract", "both", "same"])
def test_two_thousand_rows_with_one_identifier(varied):
    rows = [
        SourceRow(
            number,
            "csv",
            f"{TITLE} {'x' * (number if varied in ('title', 'both') else 1)}",
            ABSTRACT + (f" Site {number}." if varied in ("abstract", "both") else ""),
            doi="10.1234/a",
        )
        for number in range(1, 2001)
    ]
    start = perf_counter()
    records = deduplicate(rows)
    assert perf_counter() - start < 2
    assert sum(len(record.rows) for record in records) == 2000
    assert len(records) == (1 if varied == "same" else 2000)


PLACEHOLDERS = [
    "[No abstract available]",
    "No abstract available.",
    "NO ABSTRACT AVAILABLE",
    "Abstract not available",
    "<p>No abstract is available for this article.</p>",
    "Abstract: No abstract available",
    "N/A",
    "-",
    "抄録なし",
    "抄録はありません。",
]


@pytest.mark.parametrize("text", PLACEHOLDERS)
def test_placeholder_abstract_is_held_and_original_text_retained(text):
    (record,) = deduplicate([SourceRow(1, "csv", "Trial", text)])
    assert record.hold_reason == "no_abstract" and record.abstract is None
    assert record.rows[0].abstract == text


@pytest.mark.parametrize(
    "text",
    [
        "No abstract available. We randomly assigned adults to two groups.",
        "Abstract",
        "N/A was recorded for missing visits.",
        "抄録なしの文献を調べた。",
    ],
)
def test_phrase_inside_an_abstract_is_not_a_placeholder(text):
    (record,) = deduplicate([SourceRow(1, "csv", "Trial", text)])
    assert record.hold_reason is None and record.abstract == text


def test_placeholder_is_replaced_by_lookup_and_exported():
    content = (
        b"TY  - JOUR\nTI  - Trial\nAB  - [No abstract available]\n"
        b"AN  - PMID: 7\nER  -\n"
    )
    result = Script(xml(article(doi="", abstract="We randomized adults."))).run(content)
    (record,) = result.records
    assert record.abstract == "We randomized adults." and record.hold_reason is None
    assert result.provenance[1]["abstract"] == "pubmed"
    output = export_ris(result.records, {1: 0.5}, "model")
    (row,) = parse(output.encode()).rows
    assert row.abstract == record.abstract
    assert "[No abstract available]" in output
    assert "[No abstract available]" in export_csv(result.records, {1: 0.5}, "model")


def test_placeholders_from_both_services_stay_held():
    script = Script(
        xml(article(abstract="No abstract available")),
        work(abstract="<jats:p>Abstract not available.</jats:p>"),
    )
    (record,) = script.run(b"7").records
    assert record.hold_reason == "no_abstract" and record.abstract is None


def test_wrong_identifier_does_not_import_another_abstract():
    script = Script(xml(article(doi="", title=f"{TITLE}: results at 52 weeks")))
    content = f"title,pmid\n{TITLE}: results at 12 weeks,7".encode()
    (record,) = script.run(content).records
    assert record.hold_reason == "conflicting_details" and record.abstract is None


def test_crossref_title_without_its_numbered_subtitle_is_the_same_report():
    script = Script(xml(), work(title=[TITLE], abstract="Text"))
    content = f"title,pmid,doi\n{TITLE}: a 12-week trial,7,10.1234/a".encode()
    (record,) = script.run(content).records
    assert record.hold_reason is None and record.abstract == "Text"
