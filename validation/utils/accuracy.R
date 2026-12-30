#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Sensitivity, specificity, Wilson intervals and matched cutoffs.
# Inputs:  Record tables with a label, scores and filter decisions.
# Outputs: Functions and constants only.
# Depends: tidyverse.

#4. Constants -----
Z_95 <- qnorm(0.975)
SCORE_COLUMNS <- c("1.16" = "jev_1_16_0_score", "1.14" = "jev_1_14_0_score")
RECOMMENDED_CUTOFF <- 12 # hundredths
CAUTIOUS_CUTOFF <- 2 # hundredths; given by the rule fixed before scoring
ALL_CUTOFFS <- 0:100
ACCURACY_COLUMNS <- c(
  "sensitivity_percent", "sensitivity_percent_ci_low", "sensitivity_percent_ci_high",
  "specificity_percent", "specificity_percent_ci_low", "specificity_percent_ci_high",
  "rct_reports_missed", "rct_reports", "retained", "records"
)

#5. Function definitions -----
format_percent <- function(proportion) sprintf("%.2f", 100 * proportion)

format_cutoff <- function(hundredths) sprintf("%.2f", hundredths / 100)

# A "method" is a function that says for every record whether it is retained.
keeps_by_score <- function(version, cutoff_hundredths) {
  score_column <- SCORE_COLUMNS[[version]]
  function(records) {
    round(as.numeric(records[[score_column]]) * 100, digits = 6) >= cutoff_hundredths
  }
}

keeps_by_filter <- function(filter_column) {
  function(records) records[[filter_column]] == "1"
}

# Sensitivity and specificity in one set of records.
measure_rates <- function(records, keeps, label = "corrected_rct", is_weighted = FALSE) {
  if (is_weighted) {
    records <- records %>% filter(cohort_weight != "")
    weights <- as.numeric(records$cohort_weight)
  } else {
    weights <- rep(1, nrow(records))
  }
  is_trial <- records[[label]] == "1"
  is_retained <- keeps(records)
  c(
    sensitivity = sum(weights[is_trial & is_retained]) / sum(weights[is_trial]),
    specificity = 1 - sum(weights[!is_trial & is_retained]) / sum(weights[!is_trial])
  )
}

# Every record counts once, as in the main analysis.
pooled_rates <- function(records, cohorts, keeps, ...) {
  measure_rates(records %>% filter(cohort %in% cohorts), keeps, ...)
}

# Equal weight for every dataset.
mean_rates <- function(records, cohorts, keeps, ...) {
  per_dataset <- map(cohorts, \(dataset) pooled_rates(records, dataset, keeps, ...))
  Reduce(`+`, per_dataset) / length(cohorts)
}

# Sampling weights and equal weight for every dataset, as in the supplementary analysis.
weighted_rates <- function(records, cohorts, keeps) {
  mean_rates(records, cohorts, keeps, is_weighted = TRUE)
}

# Highest cutoff, in hundredths, at least as sensitive as the comparator filter.
find_matched_cutoff <- function(records, cohorts, comparator, estimate = pooled_rates,
                                version = "1.16") {
  in_group <- records %>% filter(cohort %in% cohorts)
  target <- estimate(in_group, cohorts, comparator)[["sensitivity"]]
  sensitivities <- map_dbl(ALL_CUTOFFS, function(cutoff) {
    estimate(in_group, cohorts, keeps_by_score(version, cutoff))[["sensitivity"]]
  })
  max(ALL_CUTOFFS[sensitivities >= target - 1e-10])
}

wilson_interval <- function(proportion, total) {
  centre <- proportion + Z_95^2 / (2 * total)
  half_width <- Z_95 * sqrt(proportion * (1 - proportion) / total + Z_95^2 / (4 * total^2))
  scale <- 1 + Z_95^2 / total
  c(max(0, centre - half_width) / scale, min(scale, centre + half_width) / scale)
}

# Records retained, and RCT reports missed, in the full datasets.
count_records <- function(records, cohorts, keeps) {
  in_group <- records %>% filter(cohort %in% cohorts)
  is_retained <- keeps(in_group)
  c(retained = sum(is_retained), missed = sum(in_group$corrected_rct == "1" & !is_retained))
}

# One row holding the ACCURACY_COLUMNS of one method.
describe_accuracy <- function(records, cohorts, keeps) {
  in_group <- records %>% filter(cohort %in% cohorts)
  trial_count <- sum(in_group$corrected_rct == "1")
  rates <- measure_rates(in_group, keeps)
  counts <- count_records(in_group, cohorts, keeps)
  cells <- c(
    format_percent(c(rates[[1]], wilson_interval(rates[[1]], trial_count))),
    format_percent(c(rates[[2]], wilson_interval(rates[[2]], nrow(in_group) - trial_count))),
    counts[["missed"]], trial_count, counts[["retained"]], nrow(in_group)
  )
  as_tibble(as.list(set_names(as.character(cells), ACCURACY_COLUMNS)))
}
