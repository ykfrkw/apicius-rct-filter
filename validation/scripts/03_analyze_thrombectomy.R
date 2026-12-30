#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate supplement section S5 (the thrombectomy dataset on its own).
#          thrombectomy_planned.csv is the planned analysis with the labels as distributed; only
#          its main analysis of 2,230 records is recalculated.
#          thrombectomy_without_protocols.csv and thrombectomy_corrected_labels.csv are post hoc.
# Inputs:  Your own download (zip file or Final_evaluation.xlsx) as the first argument;
#          data/{scores,thrombectomy_rows,label_changes}.csv.
# Outputs: results/{thrombectomy_planned,thrombectomy_without_protocols,
#          thrombectomy_corrected_labels}.csv. Counts and rates.
# Depends: scripts/00_prepare.R, utils/{thrombectomy,paired}.R.
# Usage:   Rscript scripts/03_analyze_thrombectomy.R path/to/download.zip

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "thrombectomy.R"))
source(here::here("utils", "paired.R"))

#5. Constants -----
JEV_NAME <- "Jev 0.12"
CLASSIFIER_NAME <- "Cochrane RCT Classifier"
COMPARATORS <- list(
  "Cochrane balanced" = keeps_by_filter("balanced"),
  "Cochrane high-sensitivity" = keeps_by_filter("high_sensitivity"),
  "Cochrane RCT Classifier" = keeps_by_filter("classifier")
)
NO_COMPARISON <- tibble(
  difference_points = "", difference_ci_low = "", difference_ci_high = "", verdict = ""
)

#6. Function definitions -----
measure_specificity <- function(records, keeps) {
  others <- records %>% filter(distributed_rct == "0")
  1 - sum(keeps(others)) / nrow(others)
}

describe_counts <- function(records, keeps) {
  trials <- records %>% filter(distributed_rct == "1")
  others <- records %>% filter(distributed_rct == "0")
  rct_kept <- sum(keeps(trials))
  other_kept <- sum(keeps(others))
  sensitivity <- rct_kept / nrow(trials)
  specificity <- measure_specificity(records, keeps)
  sensitivities <- format_percent(c(sensitivity, wilson_interval(sensitivity, nrow(trials))))
  specificities <- format_percent(c(specificity, wilson_interval(specificity, nrow(others))))
  trial_count <- nrow(trials)
  other_count <- nrow(others)
  cells <- list(
    rct_kept = rct_kept,
    rct_missed = trial_count - rct_kept,
    other_kept = other_kept,
    other_removed = other_count - other_kept,
    sensitivity_percent = sensitivities[[1]],
    sensitivity_percent_ci_low = sensitivities[[2]],
    sensitivity_percent_ci_high = sensitivities[[3]],
    specificity_percent = specificities[[1]],
    specificity_percent_ci_low = specificities[[2]],
    specificity_percent_ci_high = specificities[[3]],
    retained = rct_kept + other_kept
  )
  as_tibble(map(cells, as.character))
}

# Jev minus the method, among the records labeled as RCTs.
compare_with_jev <- function(records, keeps, is_jev_more_specific) {
  trials <- records %>% filter(distributed_rct == "1")
  is_kept_by_jev <- keeps_by_score("1.16", RECOMMENDED_CUTOFF)(trials)
  is_kept_by_method <- keeps(trials)
  jev_only <- sum(is_kept_by_jev & !is_kept_by_method)
  method_only <- sum(is_kept_by_method & !is_kept_by_jev)
  interval <- tango_interval(jev_only, method_only, nrow(trials))
  missed_by_method <- sum(!is_kept_by_method)
  best_lower_limit <- tango_interval(missed_by_method, 0, nrow(trials))[[1]]
  difference <- (jev_only - method_only) / nrow(trials)
  tibble(
    difference_points = format_percent(difference),
    difference_ci_low = format_percent(interval[[1]]),
    difference_ci_high = format_percent(interval[[2]]),
    verdict = judge_noninferiority(interval, best_lower_limit, is_jev_more_specific)
  )
}

describe_method <- function(records, name) {
  keeps <- COMPARATORS[[name]]
  jev_keeps <- keeps_by_score("1.16", RECOMMENDED_CUTOFF)
  is_jev_more_specific <-
    measure_specificity(records, jev_keeps) > measure_specificity(records, keeps)
  comparison <- compare_with_jev(records, keeps, is_jev_more_specific)
  # The decision rule fixed before scoring applies to the two filters.
  # The comparison with the classifier was secondary.
  if (name == CLASSIFIER_NAME) {
    comparison <- comparison %>% mutate(verdict = "")
  }
  bind_cols(tibble(method = name), describe_counts(records, keeps), comparison)
}

describe_block <- function(records, label) {
  jev_row <- bind_cols(
    tibble(method = JEV_NAME),
    describe_counts(records, keeps_by_score("1.16", RECOMMENDED_CUTOFF)),
    NO_COMPARISON
  )
  bind_rows(jev_row, map(names(COMPARATORS), \(name) describe_method(records, name))) %>%
    mutate(records_analyzed = label, .before = method)
}

analyze_without_protocols <- function(records) {
  is_relabeled <- records$distributed_rct == "1" & records$corrected_rct == "0"
  left_out <- list(
    "Without the 26 RCT-labeled records with protocol wording in the title" =
      records$distributed_rct == "1" & records$has_protocol_title,
    "Without all 27 protocols" = is_relabeled & !records$pmid %in% names(NOT_ONE_TRIAL),
    "Without all 29 records relabeled as non-RCT" = is_relabeled
  )
  imap(left_out, \(is_left_out, label) describe_block(records[!is_left_out, ], label)) %>%
    bind_rows()
}

# The same comparison with the final labels. The decision rule was fixed for the labels as
# distributed, so no verdict is given. describe_block() reads the reference from distributed_rct.
analyze_corrected_labels <- function(records) {
  records %>%
    mutate(distributed_rct = corrected_rct) %>%
    describe_block("Corrected labels") %>%
    select(!verdict)
}

analyze_thrombectomy <- function(path) {
  records <- read_thrombectomy(path)
  write_result(describe_block(records, "Main analysis"), "thrombectomy_planned.csv")
  write_result(analyze_without_protocols(records), "thrombectomy_without_protocols.csv")
  write_result(analyze_corrected_labels(records), "thrombectomy_corrected_labels.csv")
  save_session_info()
}

#7. Executed statements -----
arguments <- commandArgs(trailingOnly = TRUE)
if (length(arguments) != 1) {
  stop("Usage: Rscript scripts/03_analyze_thrombectomy.R path/to/download.zip")
}
analyze_thrombectomy(arguments[[1]])
