<!--
Purpose: Explain how to score references and prepare a screening file.
Inputs: A local bibliography and a Jev API key.
Outputs: Scores, screening files, methods and PRISMA counts.
Depends: Python 3.12 or later and APICIUS RCT Filter.
-->

# APICIUS RCT Filter

APICIUS RCT Filter scores how closely a title and abstract resemble a report of a
randomized trial in humans. It groups records that share a DOI or PMID,
checks for conflicting details, and keeps records without scores for manual
review. You choose whether to apply a cutoff after scoring.

A score is not a probability. The model can miss trial reports and give high
scores to other publications. It does not assess full texts, eligibility for
your review, or risk of bias. Check the records left out before relying on
a cutoff. Notice checks may be incomplete and do not change scores.

The filter looks for reports of trial results. Protocols without results and
ongoing trials are meant to score low, so search for them separately, for
example in trial registries.

## Quick start: ask an AI assistant

You need your own API key for Jev, the AI model that does the scoring. Create
one in the [TypeSafe console](https://console.typesafe.ai/keys). Use of Jev is
charged to your account there, separately from ChatGPT or Claude.

Then paste this into an assistant that can run commands on your computer, such
as Claude Code or Codex. In an ordinary ChatGPT or Claude chat, it can only
guide you while you run the commands yourself.

```text
Help me find reports of randomized trials in my reference list with APICIUS RCT
Filter: https://github.com/ykfrkw/apicius-rct-filter

1. Read the README in that repository and follow it.
2. Check that I have Python 3.12 or later, then install the filter in a virtual
   environment.
3. Tell me how to set my Jev API key as the environment variable
   TYPESAFE_AI_API_KEY in my own terminal. Never ask me to paste the key into
   this chat, and do not print it or save it in a file.
4. Ask me where my reference file is (RIS, NBIB, CSV, TSV, or a list of PMIDs or
   DOIs).
5. Run "rct-filter score" on it. Show me the estimated cost and wait for my yes
   before you accept it.
6. Split the results at the recommended cutoff of 0.12. Ask me first whether the
   file holds all of my search results.
7. Tell me how many records were kept, left out and held, and which file to
   import into my screening tool. Remind me that a cutoff can miss trials and
   that protocols and ongoing trials need a separate search.
```

The assistant may read your reference file, so check that you may share it.

## Install

Use Python 3.12 or later. Run these commands in a virtual environment.

```sh
git clone https://github.com/ykfrkw/apicius-rct-filter.git
cd apicius-rct-filter
python -m pip install .
```

Set `TYPESAFE_AI_API_KEY` in your shell environment using your own Jev key.
Keep it out of command arguments, reference files, and shared folders.

## Score a file

```sh
rct-filter score references.ris
```

Use RIS, NBIB, CSV, TSV, or a list of PMIDs or DOIs. For a small example,
save these lines as `example.csv` and run `rct-filter score example.csv`.

```csv
title,abstract
Study A,We randomly assigned participants to two treatment groups.
Study B,We reviewed published studies.
Study C,
```

By default the program looks up identifiers, estimates the cost of scoring
the remaining records and asks for confirmation. Press Enter to decline.
You pay the API provider for requests made with your key. The estimate
uses half the serialized request length in characters, rounded up to a whole
token, at $0.042 per million input tokens. Displayed estimates round up to
cents. Actual usage and provider charges may differ.

- `--no-lookup` skips PubMed and Crossref for a new list.
- `--output results` chooses a folder. The default is beside the input, with
  `-rct` appended to its stem.
- `--max-usd 1.00` sets the cumulative limit for the folder. The default is
  $1.00. Scoring will not start if the estimate exceeds the remaining limit.
- `--yes` accepts the estimate without a prompt.
- `--score-titles` also scores records without an abstract. A resumed folder
  keeps this choice.

By default records without an abstract are not sent, and all of them stay in
the screening list. With `--score-titles` they are scored from the title alone
and selected by the same cutoff; those without a title still stay in the list.

The histogram runs from 0 to 1 in ten bins. Higher scores indicate a closer
match. Inspect `all-scores.csv` or `all-scores.ris` for scores and hold
reasons. `row-map.csv` links each readable input row to a unique record.
The methods paragraph and settings are in `method-report.txt` and
`method-report.json`.

Press Ctrl+C to stop. Run the same command again to resume. Keep
`state.json` and `checkpoints/` together. A resume uses the saved lookup
results and completed scores. Use a new output folder if you change the
input, want to repeat lookups or change lookup settings. Run only one
command per folder at a time.

A lost response can mean that the provider processed the request. Its
estimated cost counts against the limit. Such records remain on hold unless
you explicitly add `--retry-uncertain`, which can cause a second charge.

## Choose records for screening

```sh
rct-filter split references-rct --all
rct-filter split references-rct --cutoff 0.12 --complete-search yes
```

Use one command at a time. We recommend a cutoff of 0.12 for the model
version and question built into this release. We came to prefer 0.12 with
version 1.14.0 after seeing results from the same datasets and from our living
systematic review, and adopted it for 1.16.0. The rule fixed before scoring
gave 0.02. A cutoff does not guarantee that no trial is missed. You can
choose another number from 0 to 1 or keep all records. Splitting uses saved scores offline
and replaces the selection files and method report. After resuming scoring,
run the split again to update the selection.

Import `for-screening.ris` or `for-screening.csv` into your screening tool.
These files include all held records and every score at or above the cutoff.
The other RIS and CSV files contain the scored records retained
(`at-or-above`), the lower scores (`left-out`), and the unscored records
(`held`). With `--all`, every scored record is retained.

Use `prisma-counts.csv` or `prisma-counts.txt` for the flow diagram.
Set `--complete-search yes` only when all search results were imported.
Use `no` to leave the identified count unrecorded or `unknown` (the default)
if unsure. Counts refer to records. Enter the actual number screened
separately.

## Report your use

You can adapt this text for the Methods and Results of your review. Fill in the
items in brackets and delete those that do not apply. For a protocol, use the
future tense. Supplement S6 of the paper (in preparation) gives the same text.
Until the paper is available, cite the software as described in
[CITATION.cff](CITATION.cff). The `method-report.txt` and `prisma-counts.csv`
files hold most of the details.

The accuracy figures are for scoring records without an abstract from the title
alone (`--score-titles`). If you retain all of these records, as the software
does by default, use 99.89% and 90.72% instead.

> **Methods (selection process).** We used the APICIUS RCT Filter [citation] for
> the initial screening of the search results, to identify reports of randomized
> trials. The filter sends the title and abstract of each record to an AI model,
> Jev (TypeSafe AI, version jev-1.16.0), with one fixed question, and returns a
> score from 0 to 1. We ran it on [date] with version [number] of the software
> and retained records with a score of 0.12 or higher, the recommended cutoff
> [or: another cutoff, with the reason]. We chose this filter because, in six
> datasets (16,049 records), it had a sensitivity of 99.79% and a specificity of
> 94.61% at this cutoff, with labels corrected by its developer [citation].
> Records without an abstract were [all retained / scored from the title alone].
> Records that could not be scored were screened by [the authors]. Records below
> the cutoff were excluded without individual human screening. As a check, the
> filter retained [number] of the [number] RCT reports that we already knew[, and
> [initials] screened a random sample of [number] excluded records]. Because the
> filter is designed to remove protocols without results, we searched for ongoing
> and unpublished trials in [trial registries].
>
> **Results (study selection).** The searches identified [number] records. After
> removal of [number] duplicates, the APICIUS RCT Filter excluded [number] records
> and retained [number][, including [number] without an abstract and [number] that
> could not be scored for other reasons]. We then screened the titles and
> abstracts of the retained records. [Of the [number] excluded records that we
> checked, [number] were RCT reports.]

In the PRISMA 2020 flow diagram, report the excluded records as "Records marked
as ineligible by automation tools".

## What leaves your computer

Lookup sends PMIDs and DOIs to PubMed before the cost prompt, and to Crossref
the DOIs of records that PubMed lacks or could not answer about, whose details
differ from those in PubMed, or that still have no title or abstract. For the
other records, a retraction or correction that only Crossref knows of is therefore
not noticed.

Scoring sends the title and full abstract of each eligible record, or the title
alone with `--score-titles`, with the fixed question and model identifier to
Jev, using your key for authentication. Author fields, affiliations and notes
are not sent separately.
Check that you may share the text. Local files contain the original references
and abstracts in plain text. Protect the output folder.

## Validation

The paper pools six datasets (16,049 records). The main pooled analysis was added
after the results were known. It uses labels changed in 196 records, after
results had been seen: six AI models and then the author checked records of all
six datasets, and the author then judged the records that Jev at 0.12 or the
balanced filter missed. That last step looked only at missed records, so it
favors both; results without it are given. Most labels were not
reviewed by a person.

On the thrombectomy dataset alone, the planned analysis with its original labels
did not meet our criterion for being at least as good as either Cochrane filter.
In post hoc analyses that leave records out, the criterion against the balanced filter was met with only
the 27 protocols left out, but not with only the 26 found by title, and the
comparison was inconclusive with all 29 left out.

That dataset also comes with the decisions of the Cochrane RCT Classifier. With
the corrected labels (post hoc), the classifier missed 2 of 121 RCT reports, with
a specificity of 73.16%; Jev at 0.12 missed none, with a specificity of 98.58%
(difference in sensitivity, 1.65 points; 95% CI, -1.48 to 5.83). With the
original labels, the classifier missed 2 of the 147 records labeled as RCTs and
Jev missed 26; all 26 were protocols or design papers.

[validation/](validation/README.md) holds our scores and the filter decisions,
every label the author changed, and scripts that recalculate the results. The
changed records show their original label; the other labels of the source
datasets are not redistributed.

## Development

With [uv](https://docs.astral.sh/uv/), run the tests and the lint check:

```sh
uv sync --frozen
uv run pytest
uv run ruff check .
```

## License and citation

The code is available under the [Apache License 2.0](LICENSE). The license does
not grant permission to use the name APICIUS. The data in `validation/data/`
and the results and figures in `validation/` have their own terms, described in
[validation/data/LICENSE.md](validation/data/LICENSE.md).

The paper is in preparation. Until it is available, cite the software as
described in [CITATION.cff](CITATION.cff).
