# Validation data and scripts

These files let you recalculate the accuracy of APICIUS RCT Filter reported in
the paper. They cover 16,049 PubMed records from six public datasets: 13,819
records from five datasets, scored with Jev 1.14.0 and 1.16.0, and 2,230
thrombectomy records, scored once with Jev 1.16.0, using the same question.

A score is not a probability and does not prove that a report is a randomized
trial. The recommended cutoff of 0.12 applies only to Jev 1.16.0 with this
question. The rule fixed before scoring gave 0.02. We had come to prefer 0.12
with version 1.14.0 and adopted it for 1.16.0 after seeing the results.

## Recalculate the results

Use Python 3.12 or later. From this directory:

```sh
python -m pip install openpyxl matplotlib
python scripts/reconstruct_reference.py --source-dir original_sources --download --out reference_local.csv
python scripts/reproduce_results.py reference_local.csv
python scripts/draw_figures.py
```

The first script fetches the five original datasets from their public addresses,
checks that they are the versions used in the study, and rebuilds the reference
labels on your computer. No model is called and nothing is charged.

For the six datasets and the thrombectomy dataset, first download that dataset
yourself from its distributor ([Vallamchetla and Patel](https://doi.org/10.17632/2mnnrd7nwb.1),
CC BY-NC 4.0). Then run, with the path to your download:

```sh
python scripts/reproduce_thrombectomy.py path/to/download.zip
python scripts/reproduce_six_datasets.py reference_local.csv path/to/download.zip
```

Both scripts also accept `Final_evaluation.xlsx` taken from the zip file. They
check the SHA-256 of the file, read the labels and classifier decisions, apply the
rule for protocols (supplement section S9) and write counts and rates only.

| In the paper | Output | Script |
|---|---|---|
| Table 1 and Figure 1 | `results/table1.csv`, `figures/figure1.png` | `reproduce_six_datasets.py` |
| Table S14 (main analysis only) and Table S15 | `results/table_s14.csv`, `results/table_s15.csv` | `reproduce_thrombectomy.py` |
| Table S18 | `results/table_s18.csv` | `reproduce_six_datasets.py` |
| Table S19 and Figure S4 | `results/table_s19.csv`, `figures/figureS4.png` | `reproduce_six_datasets.py` |
| Table S5, except the AI-only rows | `results/table_s5.csv` | `reproduce_results.py` |
| Tables S8 to S12 | `results/table_s8.csv` to `results/table_s12.csv` | `reproduce_results.py` |
| Table S16 and Table S17 | `results/table_s16.csv`, `results/table_s17.csv` | `reproduce_results.py` |
| Figures S1 and S3 | `figures/figureS1.*`, `figures/figureS3.*` | `draw_figures.py` |

## The six datasets pooled

This analysis was added after the results were known. In `table1.csv`, 27
thrombectomy protocols without results, labeled as RCTs by their dataset, count
as other records. `table_s19.csv` keeps the labels as distributed. The planned
analysis of the thrombectomy dataset alone, with its original labels, did not
meet the criterion against either Cochrane filter.

## The thrombectomy dataset on its own

`table_s14.csv` is the planned analysis, with the labels as distributed: Jev did
not meet the criterion against either Cochrane filter. `table_s15.csv` is post
hoc and leaves protocols out: the criterion against the balanced filter was met
with all 27 protocols left out, not with only the 26 found by title.

The repository does not reproduce the second block of Table S14 in the paper, the
analysis of all 2,252 distributed rows. It needs our scores of the rows outside
the main analysis, which would reveal their labels.

## The five main datasets

"Human-confirmed" and "corrected" labels mean the original labels with 155 changes
confirmed by a clinician; most labels were not reviewed by a person.
`results/table_s17.csv` counts every record once: these changes are applied to all
13,819 records, and the datasets are pooled
without weights. The 95% confidence intervals are Wilson intervals and do not
include differences between datasets. The ROC curves use the same method. This was
made the main analysis of these datasets after seeing the results. It does not
correct errors that remain in labels that were not reassessed, and larger
datasets have more influence.

`results/table_s10.csv` gives the weighted analysis, which uses the sampling
weights in `data/audit_weights.csv` and gives each dataset equal weight. The
cutoffs that match the sensitivity of the Cochrane filters are higher there: 0.53
rather than 0.30 for the balanced filter (five datasets) and 0.31 rather than 0.18
for the high-sensitivity filter (three datasets).

We do not redistribute the original labels, because some of the source datasets
do not state terms for reuse. The original labels of the 733 reassessed records
can, however, be inferred from the sampling weights. Keep `original_sources/` and
`reference_local.csv` for your own use under the terms of each source.

## What was fixed beforehand

The analysis plans are not included in this repository. What we say about them
rests on our own records, which cannot be checked from here.

- For the first test of the question, its refinement, the seven-journal test and
  the CREAT test, the plan and the first results were committed together, so the
  commit history does not show which came first.
- For Jev 1.14.0, the plans named 0.16 as the primary cutoff and 0.12 as the
  secondary one. For Jev 1.16.0, the rule fixed before scoring gave 0.02, and 0.12
  was a reference value.
- The plan for refining the question said that the new wording would not be
  applied to the 926 Clinical Hedges records. The chosen question was later run on
  them at the author's request. That run is not an independent test.
- The CREAT plan says that the performance of the balanced filter had not been
  seen. In fact, its results for CREAT random had been displayed in a trial run
  just before that plan was fixed. The plan, the question and the cutoffs were not
  changed afterwards.
- The seven-journal and CREAT plans kept the original labels. We decided to
  correct labels after seeing those results.
- The thrombectomy plan fixed the question and the cutoff of 0.12 before that
  dataset was scored. AI assistants had by then seen the numbers of labels and
  example titles, some with labels, but no Jev score or filter decision.
- Departures from the protocol of the later dataset search are listed in
  supplement section S8.

## Two reviews by the clinician

Six AI models agreed on 157 label changes. One clinician reviewed them twice.

1. The first review was blinded to the original labels, the scores, the filter
   decisions and the AI judgments. It confirmed 139 changes and declined 18.
2. The second look, on 30 December 2026, covered only those 18. The results were
   already known, it was not blinded, and an AI assistant had given its view
   beforehand. The clinician accepted 15 changes, declined 2 and was uncertain
   about 1, which kept its original label. One of the 2 (PMID 36563534) was then
   accepted, to treat it like a similar record (PMID 24709016).

The second look therefore changed 16 labels: 7 from RCT to non-RCT and 9 from
non-RCT to RCT. This favored Jev. All 7 were records that Jev had missed at 0.12, so
its missed reports fell from 18 to 11; those of the balanced filter fell from 28
to 27. `results/table_s11.csv` gives Table S17 with the first review only.

The rule fixed before scoring gave a cutoff of 0.02. `results/table_s12.csv` gives its
results with the final labels and with the first review only.

## Datasets

| File in `data/` | Records | Role | Source |
|---|---:|---|---|
| `study_type_teller.csv` | 2,547 | Development | [Doneva et al.](https://doi.org/10.1017/rsm.2025.10031), [files](https://github.com/Ineichen-Group/StudyTypeTeller) |
| `clinical_hedges.csv` | 926 | Development | [Marshall et al.](https://doi.org/10.1002/jrsm.1287), [files](https://github.com/ijmarshall/robotsearch) |
| `seven_journals.csv` | 892 | External | [Windisch and Zwahlen](https://doi.org/10.5281/zenodo.12737176), [Dryad](https://doi.org/10.5061/dryad.gb5mkkx00) |
| `creat_random.csv` | 4,995 | External | [Qin et al.](https://doi.org/10.1017/rsm.2025.3), [files](https://github.com/RuringQinXuan/RCT_recognition_lightgbm) |
| `creat_cancer.csv` | 4,459 | External | Same source as `creat_random.csv` |
| `thrombectomy.csv` | 2,230 | External, added later | [Vallamchetla and Patel](https://doi.org/10.17632/2mnnrd7nwb.1) |

Both CREAT datasets were built from a search that used the Cochrane
high-sensitivity filter, so they cannot be used to evaluate that filter.
Records are publications, not unique trials. Clinical Hedges informed the final
wording of the question.

## Records without an abstract

In this evaluation, 652 records without an abstract were scored from the title
alone. At a cutoff of 0.12, this missed 5 of the 34 trial reports among them; the
balanced filter missed 2. Our recommended cutoff refers to this title-only scoring.

Keeping all such records for screening is an optional, more cautious setting. In
the five datasets it avoided those 5 misses (6 rather than 11) but kept 553 more
records (3,045 rather than 2,492), so the reduction against the balanced filter
was 9% rather than 25%. See `results/table_s9.csv`. By default, the software
keeps all these records without scoring them; use `--score-titles` for the
title-only scoring evaluated here.

Lowering the overall cutoff gave the same number of misses with fewer records: at
0.07, 6 were missed and 2,686 records kept. We do not recommend 0.07, because we
identified it after seeing these results.

## Columns

| Column | Meaning |
|---|---|
| `pmid`, `doi`, `title`, `authors`, `journal`, `year` | Citation, retrieved from PubMed at `metadata_retrieved_utc` |
| `jev_1_14_0_score`, `jev_1_16_0_score` | Score from 0 to 1, as returned |
| `input_sha256_prefix16` | First 16 characters of the SHA-256 of the title and abstract sent to Jev 1.16.0 |
| `balanced`, `high_sensitivity` | 1 if the Cochrane filter retained the record in PubMed. Empty for the high-sensitivity filter in CREAT |
| `abstract` and the `abstract_*` columns | Present for 2,405 articles whose CC BY or CC0 license we confirmed, with the license and its source |

One title in `creat_random.csv` (PMID 25907621) carried an author's email address in
PubMed; we removed the address. The citation and the abstract may differ slightly from the text that was
scored. An empty abstract means that we did not confirm a license, not that the
article has no abstract. `scripts/retrieve_pubmed.py` fetches current abstracts
for your own use.

| File in `data/` | Contents |
|---|---|
| `clinician_adjudications.csv` | Decisions of one clinician on the 157 label changes proposed unanimously by six AI models. `clinician_verdict`: first review (24 RCT, 133 non-RCT; 139 labels changed). `second_verdict`: second look at 18 records, as given. `final_verdict`: the label used (26 RCT, 131 non-RCT; 155 labels changed) |
| `audit_weights.csv` | Sampling weights of the 733 reassessed records, used only for the weighted results |
| `thrombectomy.csv` | Row number in the distributor's file, PMID, our Jev 1.16.0 score, our PubMed results for both Cochrane filters and the RCT tag, and MEDLINE indexing. No title, abstract, label or classifier decision |
| `pubmed_tags.csv` | PubMed RCT tag and MEDLINE indexing of the 13,819 records, looked up on 29 December 2026 |
| `records_without_abstract.csv` | The 652 records that had no abstract in PubMed when scored |
| `prompt.json` | The question sent to Jev |
| `manifest.json` | Record counts and SHA-256 of every data file |

No file holds a label of the thrombectomy dataset. However, the original labels of
PMID 37740419 can be inferred from the script and Table S14.
Many other thrombectomy labels, mainly those of records scoring below 0.12, can
also be inferred from our scores together with the published results.

The clinician judged only the proposed changes. The corrected labels are not a
complete independent reference standard.

## Terms

Our scores, filter decisions, PubMed tag results, clinician decisions and weights, and
the files in `results/` and `figures/`, are available under CC BY 4.0. See [data/LICENSE.md](data/LICENSE.md) for what this covers.
Please cite the original datasets as well. The data are meant for research and
for checking our results, not for training a substitute for Jev.
