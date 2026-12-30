# Validation data and scripts

These files let you recalculate the accuracy of APICIUS RCT Filter reported in
the paper. They cover 16,049 PubMed records from six public datasets: 13,819
records from five datasets, scored with Jev 1.14.0 and 1.16.0, and 2,230
thrombectomy records, scored once with Jev 1.16.0, using the same question.

A score is not a probability and does not prove that a report is a randomized
trial. The recommended cutoff of 0.12 applies only to Jev 1.16.0 with this
question. We came to prefer 0.12 with version 1.14.0 after seeing results from
the same datasets and from our living systematic review, and adopted it for
1.16.0. The rule fixed before scoring gave 0.02.

## Recalculate the results

The scripts are written in R. You need R 4.5 or later and these packages:

```r
install.packages(c("tidyverse", "here", "digest", "curl", "jsonlite", "readxl",
                   "stringi", "pROC", "patchwork", "ragg", "testthat"))
```

Download the thrombectomy dataset yourself from its distributor
([Vallamchetla and Patel](https://doi.org/10.17632/2mnnrd7nwb.1), CC BY-NC 4.0).
Then, from this directory (`validation/`), run every stage with one command:

```sh
Rscript scripts/run_all.R path/to/download.zip
```

Or run one stage at a time, in this order:

```sh
Rscript scripts/01_rebuild_reference.R --download
Rscript scripts/02_analyze_five_datasets.R
Rscript scripts/03_analyze_thrombectomy.R path/to/download.zip
Rscript scripts/04_analyze_six_datasets.R path/to/download.zip
Rscript scripts/05_draw_figures.R path/to/download.zip
Rscript scripts/06_check_paper.R path/to/download.zip
```

The first script fetches the five original datasets from their public addresses
into `original_sources/`, checks that they are the versions used in the study,
and rebuilds the reference labels on your computer (`reference_local.csv`). No
model is called and nothing is charged. Stages 03 to 06 also accept
`Final_evaluation.xlsx` taken from the zip file. They check the SHA-256 of the
file, read the labels and classifier decisions, apply the rule for protocols
(supplement section S3) and write counts and rates only. Each analysis stage
writes the versions it used to `session_info.txt`.

The tables of the paper can be checked against `results/` without any source
data:

```sh
Rscript -e 'testthat::test_dir("tests")'
```

The results in this directory were calculated with R 4.5.1, dplyr 1.2.1,
ggplot2 4.0.3, readxl 1.4.5, pROC 1.19.0.1, patchwork 1.3.2 and ragg 1.5.0.
Figures use Arial where it is installed.

| In the paper | Output | Script in `scripts/` |
|---|---|---|
| Table 1 | `results/six_datasets.csv` | `04_analyze_six_datasets.R` |
| Table 2 | `results/external_datasets.csv` | `04_analyze_six_datasets.R` |
| Figures 1 and 2 | `figures/figure1.png`, `figures/figure2.png` | `05_draw_figures.R` |
| AUCs with 95% CIs (DeLong) | `results/auc.csv` | `04_analyze_six_datasets.R` |
| Table S3 | `results/by_dataset.csv` | `04_analyze_six_datasets.R` |
| Table S4, datasets with thrombectomy | `results/pooled_sensitivity_analyses.csv` | `04_analyze_six_datasets.R` |
| Table S4, datasets without thrombectomy | `results/sensitivity_analyses.csv` | `02_analyze_five_datasets.R` |
| Supplement S4, matched cutoffs 0.30 and 0.18 without weights | `results/five_datasets.csv` | `02_analyze_five_datasets.R` |
| Supplement S4, versions of Jev | `results/versions.csv` | `02_analyze_five_datasets.R` |
| Supplement S5 | `results/thrombectomy_planned.csv`, `results/thrombectomy_without_protocols.csv` | `03_analyze_thrombectomy.R` |
| Numbers in the text of the main paper and supplement | printed on the console | `06_check_paper.R` |

`sensitivity_analyses.csv`, `five_datasets.csv`, `versions.csv` and `auc.csv`
also hold rows that are not in the paper.

`07_retrieve_pubmed.R` and `08_write_manifest.R` are not needed to reproduce
any result. Functions shared by the scripts are in `utils/`.

## What this repository does not reproduce

- Figure S1, the flow of the dataset search, and the numbers of that search
  (supplement S2), including the agreement between the two AI reviewers.
- The numbers of records excluded from each dataset (Table S1).
- The judgments of the six AI models: the 175 flagged records, the agreement
  columns of Table S2, the 157 unanimous changes, the 18 that the clinician
  first declined and the 334 sampled records below 0.12 (supplement S3).
- The split of the 120 CREAT records into 81 protocols or design papers and 39
  others.
- The other questions compared during development, and the RobotSearch results
  (supplement S1.1). Their scores are not included.
- The analysis of all 2,252 distributed thrombectomy rows (supplement S5).

## Data files

| File in `data/` | Contents |
|---|---|
| `scores.csv` | One row for each of the 16,049 records |
| `label_changes.csv` | Every label the author changed (184) |
| `open_license_abstracts.csv` | The 2,405 abstracts that carry a CC BY or CC0 license |
| `audit_weights.csv` | Sampling weights of the 733 reassessed records, used only for the weighted results |
| `thrombectomy_rows.csv` | Row number of each thrombectomy record in the distributor's file |
| `study_type_teller_title_keys.csv` | PMIDs of StudyTypeTeller rows that have only a title, by a hash of the title |
| `prompt.json` | The question sent to Jev |
| `manifest.json` | Record counts and SHA-256 of every data file |

Columns of `scores.csv`:

| Column | Meaning |
|---|---|
| `dataset`, `pmid`, `doi` | The record. `doi` is empty where PubMed gave none |
| `jev_1_16_0_score`, `jev_1_14_0_score` | Score from 0 to 1, as returned. Version 1.14.0 was not run on the thrombectomy dataset |
| `balanced`, `high_sensitivity` | 1 if the Cochrane filter retained the record in PubMed. The high-sensitivity filter is empty in CREAT |
| `rct_tag`, `medline` | 1 if PubMed tags the record as a randomized controlled trial, and if it is indexed in MEDLINE |
| `has_abstract` | 0 if PubMed had no abstract when the record was scored |

Columns of `label_changes.csv`:

| Column | Meaning |
|---|---|
| `dataset`, `pmid`, `doi` | The record |
| `label_before`, `label_after` | `RCT` or `non-RCT` |
| `when` | `first review`, `second look` or `after the results` |
| `reason` | Why the label was changed |

`open_license_abstracts.csv` gives title, authors, journal, year, abstract,
license and the evidence for the license. An article that is not in it may still
have an abstract. The text may differ slightly from the text that was scored.
`scripts/07_retrieve_pubmed.R` fetches current abstracts for your own use. It
needs the packages `httr2` and `xml2`, and an email address, which NCBI asks
for:

```sh
Rscript scripts/07_retrieve_pubmed.R data/scores.csv YOUR_ADDRESS local_input.jsonl
```

## Datasets

| Dataset | Records | Role | Source |
|---|---:|---|---|
| StudyTypeTeller | 2,547 | Development | [Doneva et al.](https://doi.org/10.1017/rsm.2025.10031), [files](https://github.com/Ineichen-Group/StudyTypeTeller) |
| Clinical Hedges | 926 | Development | [Marshall et al.](https://doi.org/10.1002/jrsm.1287), [files](https://github.com/ijmarshall/robotsearch) |
| Seven journals | 892 | External | [Windisch and Zwahlen](https://doi.org/10.5281/zenodo.12737176), [Dryad](https://doi.org/10.5061/dryad.gb5mkkx00) |
| CREAT random | 4,995 | External | [Qin et al.](https://doi.org/10.1017/rsm.2025.3), [files](https://github.com/RuringQinXuan/RCT_recognition_lightgbm) |
| CREAT cancer | 4,459 | External | Same source as CREAT random |
| Thrombectomy | 2,230 | External, added later | [Vallamchetla and Patel](https://doi.org/10.17632/2mnnrd7nwb.1) |

Both CREAT datasets were built from a search that used the Cochrane
high-sensitivity filter, so they cannot be used to evaluate that filter.
Records are publications, not unique trials. Clinical Hedges informed the final
wording of the question.

## Label changes

### Five datasets: 155 changes

Six AI models agreed on 157 label changes. One clinician, the author, reviewed
them twice.

1. The first review was blinded to the original labels, the scores, the filter
   decisions and the AI judgments. It confirmed 139 changes and declined 18.
2. The second look, on 30 December 2026, covered only those 18. The results were
   already known, it was not blinded, and an AI assistant had given its view
   beforehand. The clinician accepted 15 changes, declined 2 and was uncertain
   about 1, which kept its original label. One of the 2 (PMID 36563534) was then
   accepted, to treat it like a similar record (PMID 24709016).

The second look therefore changed 16 labels: 7 from RCT to non-RCT and 9 from
non-RCT to RCT. This favored Jev. All 7 were records that Jev had missed at 0.12,
so its missed reports fell from 18 to 11; those of the balanced filter fell from
28 to 27. The two proposals that were not applied are PMID 23503652 and
PMID 26568850 (both CREAT cancer).

### Thrombectomy: 29 changes

All 29 changes are from RCT to non-RCT, and were made after the results were
known: 27 protocols, 1 pooled analysis of several trials and 1 analysis of a
cohort study. An AI assistant picked the four most doubtful of the remaining RCT
labels and the author judged them. Two were relabeled (PMID 35169030 and
39462241); two stayed protocols (PMID 37740419 and 35924814).

## Which analysis was planned

### The six datasets pooled

This analysis was added after the results were known. `six_datasets.csv` counts
the 29 relabeled thrombectomy records as other records. The rows "original in
thrombectomy only" of `pooled_sensitivity_analyses.csv` keep their labels as
distributed. With those labels, the cutoffs that matched the filters were below
0.12: 0.06 (balanced filter, six datasets), 0.04 (balanced filter, four datasets)
and 0.03 (high-sensitivity filter, four datasets).

### The thrombectomy dataset on its own

The planned analysis, with the labels as distributed, is in
`thrombectomy_planned.csv`: Jev did not meet the criterion against either
Cochrane filter.

`thrombectomy_without_protocols.csv` is post hoc. Against the balanced filter,
Jev met the criterion with only the 27 protocols left out, but not with only the
26 found by title, and the comparison was inconclusive with all 29 left out. The
comparison with the high-sensitivity filter was inconclusive in all three.

The repository does not reproduce the analysis of all 2,252 distributed rows. It
needs our scores of the rows outside the main analysis, which would reveal their
labels.

### The five datasets

"Corrected" and "human-confirmed" labels mean the original labels with the 155
changes; most labels were not reviewed by a person. `five_datasets.csv` counts
every record once, without weights. The 95% confidence intervals are Wilson
intervals and do not include differences between datasets. This was made the main
analysis of these datasets after seeing the results. It does not correct errors
that remain in labels that were not reassessed, and larger datasets have more
influence.

`sensitivity_analyses.csv` has one row for each method in each analysis; the
`analysis` column names it. A cell is empty where the analysis does not report
that number. In the weighted analysis, which gives each dataset equal weight, the
cutoffs that match the sensitivity of the Cochrane filters are higher: 0.53
rather than 0.30 for the balanced filter (five datasets) and 0.31 rather than
0.18 for the high-sensitivity filter (three datasets).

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
  supplement section S2.

## Questions compared during development

The final question is in `data/prompt.json`. Before it, we compared these with
Jev 1.14.0. The "three questions" version used the lowest of three scores.

| Question | Instruction | True criterion | False criterion |
|---|---|---|---|
| Short | Does this record report the results of a randomized controlled trial? | None | None |
| With definition | Does this record report the results of a randomized controlled trial? | Reports results of a trial in which people, or groups of people, were allocated at random. Includes cluster and crossover trials, and follow-up reports or secondary analyses that compare the randomized groups. | Not randomized, quasi-randomized (for example by alternation or date), a review or meta-analysis, or a protocol without results. |
| Allocation | Does this record report results comparing groups or treatment periods to which people were randomly allocated? | Allocation at random is stated or strongly implied. Clusters and crossover periods count. | Allocation was not random, was quasi-random, or no results are reported. |
| Three questions, 1 | As the allocation question | As the allocation question | As the allocation question |
| Three questions, 2 | Were the subjects of this study living people? | The study enrolled or analysed living people. | The subjects were animals, cells, tissues or cadavers. |
| Three questions, 3 | Does this record report an individual study, rather than a review of several studies? | It reports the results of one study, including secondary analyses and follow-ups. | It is a narrative review, systematic review, meta-analysis, guideline, commentary or protocol. |

In a later exploratory run, we also sent the PubMed publication types to Jev
1.16.0 for the 13,819 records of the five datasets. At 0.12 this did not improve
the results: 13 rather than 11 RCT reports were missed, and 2,497 rather than
2,492 records retained.

## Records without an abstract

In this evaluation, 652 records without an abstract were scored from the title
alone. At a cutoff of 0.12, this missed 5 of the 34 trial reports among them; the
balanced filter missed 2. Our recommended cutoff refers to this title-only scoring.

Keeping all such records for screening is an optional, more cautious setting. In
the five datasets it avoided those 5 misses (6 rather than 11) but kept 553 more
records (3,045 rather than 2,492), so the reduction against the balanced filter
was 9% rather than 25%. By default, the software keeps all these records without
scoring them; use `--score-titles` for the title-only scoring evaluated here.

Lowering the overall cutoff gave the same number of misses with fewer records: at
0.07, 6 were missed and 2,686 records kept. We do not recommend 0.07, because we
identified it after seeing these results.

## Terms

Our scores, filter decisions, PubMed tag results, label decisions and weights,
and the files in `results/` and `figures/`, are available under CC BY 4.0.
`label_changes.csv` shows the original labels of the records in it. The 29
thrombectomy labels among them come from a
[CC BY-NC 4.0 dataset](https://doi.org/10.17632/2mnnrd7nwb.1) and keep that
license. Abstracts carry the license named in each row. See
[data/LICENSE.md](data/LICENSE.md) for what all this covers.

We do not redistribute the other original labels, because some of the source
datasets do not state terms for reuse. Those of the 733 reassessed records can,
however, be inferred from the sampling weights, and many thrombectomy labels,
mainly those of records scoring below 0.12, from our scores together with the
published results. The author judged only some labels, so the corrected labels
are not a complete independent reference standard.

Please cite the original datasets as well. Keep `original_sources/` and
`reference_local.csv` for your own use under the terms of each source. The data
are meant for research and for checking our results, not for training a
substitute for Jev.
