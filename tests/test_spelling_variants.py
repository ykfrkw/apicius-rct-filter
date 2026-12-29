"""Purpose: Merge notation variants of a report without merging other meanings.
Inputs: Titles and abstracts sharing one DOI with regional or symbolic spelling.
Outputs: Assertions in both input orders on merging, holds and original text.
Depends: pytest and engine modules.
"""

import pytest

from rct_filter.deduplicate import deduplicate
from rct_filter.exports import export_csv, export_ris
from rct_filter.records import SourceRow


def group(first, second, field="title"):
    fields = {"title": "Trial", "abstract": None}
    return deduplicate(
        SourceRow(number, "csv", **{**fields, field: text}, doi="10.1234/a")
        for number, text in enumerate((first, second), 1)
    )


SAME = [
    ("β-blockers in heart failure", "Beta-blockers in heart failure"),
    ("TNFα and IL-1β in sepsis", "TNF-alpha and IL-1 beta in sepsis"),
    ("Vitamin D 10 μg daily", "Vitamin D 10 µg daily"),
    ("Drug A versus drug B", "Drug A vs. drug B"),
    ("Drug A vs drug B", "Drug A versus drug B"),
    (
        "Haemoglobin and iron deficiency anaemia in paediatric patients",
        "Hemoglobin and iron deficiency anemia in pediatric patients",
    ),
    (
        "Behavioural weight programme for tumour survivors",
        "Behavioral weight program for tumor survivors",
    ),
    ("Foetal growth in twins", "Fetal growth in twins"),
    ("Oestrogen and oedema", "Estrogen and edema"),
    ("Diarrhoea and sleep apnoea", "Diarrhea and sleep apnea"),
    ("Randomised, double-blind", "Randomized, double-blind"),
    ("Labelled and counselling arms", "Labeled and counseling arms"),
    ("Multi-centre fibre study", "Multicenter fiber study"),
    ("Centred care in centres", "Centered care in centers"),
    ("Grey matter in ageing", "Gray matter in aging"),
    ("Magnesium sulphate analogues", "Magnesium sulfate analogs"),
    ("Leucocytes and leukaemia", "Leukocytes and leukemia"),
    ("Epley manoeuvre", "Epley maneuver"),
    ("Sleep & pain", "Sleep and pain"),
    ("Alzheimer’s disease", "Alzheimer's disease"),
    ("Follow‑up of non‐smokers", "Follow-up of non-smokers"),
    ("Ménière’s disease, ﬁrst cœliac", "Meniere's disease, first coeliac"),
    ("Sjögren in København", "Sjogren in Kobenhavn"),
    (
        "Zolpidem in patients with anaemia: a randomised trial",
        "Zolpidem in patients with anemia",
    ),
]

DIFFERENT = [
    ("β-blockers for 12 weeks", "Beta-blockers for 52 weeks"),
    ("α-blockers in heart failure", "Beta-blockers in heart failure"),
    ("TNFα in sepsis", "TNFβ in sepsis"),
    ("Behavioural programme in men", "Behavioral program in women"),
    ("Prednisone in paediatric asthma", "Prednisolone in pediatric asthma"),
    ("Hyperglycaemia in adults", "Hypoglycemia in adults"),
    ("Hyperparathyroidism in adults", "Hypoparathyroidism in adults"),
    ("Anaerobic exercise in adults", "Aerobic exercise in adults"),
    ("Drug A versus drug B", "Drug A vs drug C"),
    ("Drug A versus placebo", "Drug A and placebo"),
    ("Anaemia in paediatric patients", "Anemia in pediatric patients: protocol"),
    ("Anaemia in paediatric patients", "Erratum: Anemia in pediatric patients"),
    ("Anaemia in paediatric patients", "Anemia in pediatric patients: extension"),
    ("Protein S in venous thrombosis", "Protein Z in venous thrombosis"),
    ("Foetal outcomes after surgery", "Fatal outcomes after surgery"),
    ("Fetal outcomes after surgery", "Fatal outcomes after surgery"),
    ("Treatment for four weeks", "Treatment for weeks"),
    ("睡眠時間がある人", "睡眠時間かある人"),
]


@pytest.mark.parametrize("pair", SAME)
def test_notation_variants_merge_in_both_orders(pair):
    for first, second in (pair, pair[::-1]):
        (record,) = group(first, second)
        assert record.title == first


@pytest.mark.parametrize("pair", DIFFERENT)
def test_different_meanings_stay_apart_in_both_orders(pair):
    for first, second in (pair, pair[::-1]):
        records = group(first, second)
        assert [item.hold_reason for item in records] == ["conflicting_details"] * 2


def test_abstract_spelling_does_not_conflict_and_text_is_unchanged():
    british = (
        "Haemoglobin & oedema in paediatric tumour centres, β-blockers vs. placebo."
    )
    american = (
        "Hemoglobin and edema in pediatric tumor centers, beta-blockers versus placebo."
    )
    for first, second in ((british, american), (american, british)):
        (record,) = group(first, second, "abstract")
        assert record.abstract == first and record.hold_reason is None
        assert first in export_csv([record], {1: 0.5}, "model")
        assert first in export_ris([record], {1: 0.5}, "model")
