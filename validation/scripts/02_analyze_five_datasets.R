#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate Table S4 (datasets without thrombectomy), the matched cutoffs of the five
#          datasets and the comparison of Jev versions. Every record counts once.
# Inputs:  reference_local.csv, made by 01_rebuild_reference.R; data/scores.csv.
# Outputs: results/{five_datasets,sensitivity_analyses,versions}.csv. No model is called.
# Depends: scripts/00_prepare.R, utils/sensitivity.R.
# Usage:   Rscript scripts/02_analyze_five_datasets.R

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "sensitivity.R"))

#5. Constants -----
VERSION_GROUPS <- c("Five", "Three external")

#6. Function definitions -----
# Highest cutoff for 1.16.0 that misses no more RCT reports than 1.14.0 at 0.12 in the five
# datasets.
find_cutoff_without_more_misses <- function(records) {
  count_missed <- function(version, cutoff) {
    keeps <- keeps_by_score(version, cutoff)
    count_records(records, DATASET_GROUPS[["Five"]], keeps)[["missed"]]
  }
  miss_limit <- count_missed("1.14", RECOMMENDED_CUTOFF)
  missed <- map_dbl(ALL_CUTOFFS, \(cutoff) count_missed("1.16", cutoff))
  max(ALL_CUTOFFS[missed <= miss_limit])
}

describe_version <- function(records, group, version, cutoff) {
  keeps <- keeps_by_score(version, cutoff)
  cohorts <- DATASET_GROUPS[[group]]
  counts <- count_records(records, cohorts, keeps)
  rates <- pooled_rates(records, cohorts, keeps)
  tibble(
    datasets = group, version = paste0(version, ".0"), cutoff = format_cutoff(cutoff),
    sensitivity_percent = format_percent(rates[["sensitivity"]]),
    specificity_percent = format_percent(rates[["specificity"]]),
    rct_reports_missed = as.character(counts[["missed"]]),
    retained = as.character(counts[["retained"]])
  )
}

# Only records missed by Jev 1.16.0 or the balanced filter were reviewed last, so the comparison
# of versions is also given without that review.
compare_versions <- function(records) {
  labelings <- list(
    "corrected" = records,
    "without the review of missed records" = use_labels_before_missed_review(records)
  )
  imap(labelings, function(labeled, labels) {
    compare_versions_with(labeled) %>% mutate(labels = labels, .after = datasets)
  }) %>%
    bind_rows()
}

compare_versions_with <- function(records) {
  lower_cutoff <- find_cutoff_without_more_misses(records)
  settings <- list(
    list("1.14", RECOMMENDED_CUTOFF), list("1.16", RECOMMENDED_CUTOFF), list("1.16", lower_cutoff)
  )
  map(VERSION_GROUPS, function(group) {
    map(settings, \(setting) describe_version(records, group, setting[[1]], setting[[2]])) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

analyze_five <- function() {
  records <- read_reference(here::here("reference_local.csv"))
  write_result(analyze_five_datasets(records), "five_datasets.csv")
  write_result(build_sensitivity_analyses(records), "sensitivity_analyses.csv")
  write_result(compare_versions(records), "versions.csv")
  save_session_info()
}

#7. Executed statements -----
analyze_five()
