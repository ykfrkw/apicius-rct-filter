#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate numbers and yes-or-no statements given in the text of the main paper.
# Inputs:  Records of the six datasets; data/open_license_abstracts.csv.
# Outputs: Functions and constants only.
# Depends: utils/{tables,accuracy,six_datasets,text_numbers}.R, pROC.

#4. Constants -----
TEXT_GROUPS <- c(SIX_GROUPS, EXTERNAL_GROUPS)

#5. Function definitions -----
percent_of <- function(part, whole, digits = 0) sprintf("%.*f", digits, 100 * part / whole)

# Sensitivity and specificity, missed, RCT reports and retained records of one method.
summarize_method <- function(records, cohorts, keeps, label = "corrected_rct") {
  in_group <- records %>% filter(cohort %in% cohorts)
  rates <- measure_rates(in_group, keeps, label)
  is_retained <- keeps(in_group)
  list(
    sensitivity = rates[["sensitivity"]], specificity = rates[["specificity"]],
    missed = sum(in_group[[label]] == "1" & !is_retained),
    trials = sum(in_group[[label]] == "1"), retained = sum(is_retained), records = nrow(in_group)
  )
}

check_rates <- function(records, group) {
  cohorts <- TEXT_GROUPS[[group]]
  area <- measure_area(records %>% filter(cohort %in% cohorts))
  area_text <- sprintf("%.3f", as.numeric(c(area$auc, area$auc_ci_low, area$auc_ci_high)))
  methods <- METHODS[c("jev", comparator_keys(cohorts), "tag")]
  rates <- imap(methods, function(method, key) {
    found <- summarize_method(records, cohorts, method$keeps)
    bind_rows(
      checked(
        paste(group, key, "sensitivity and specificity"),
        format_percent(c(found$sensitivity, found$specificity))
      ),
      checked(
        paste(group, key, "missed, RCT reports, retained, records"),
        c(found$missed, found$trials, found$retained, found$records)
      )
    )
  })
  bind_rows(checked(paste(group, "AUC and 95% CI"), area_text), bind_rows(rates))
}

check_comparisons <- function(records) {
  found <- function(group, key) {
    summarize_method(records, TEXT_GROUPS[[group]], METHODS[[key]]$keeps)
  }
  fewer <- function(group, key) {
    jev <- found(group, "jev")$retained
    other <- found(group, key)$retained
    percent_of(other - jev, other)
  }
  is_more_specific <- function(group) {
    jev <- found(group, "jev")$specificity
    jev > found(group, "balanced")$specificity && jev > found(group, "high")$specificity
  }
  is_overlapping <- function(key) {
    in_group <- records %>% filter(cohort %in% SIX_GROUPS$Four)
    jev <- describe_accuracy(in_group, SIX_GROUPS$Four, METHODS$jev$keeps)
    other <- describe_accuracy(in_group, SIX_GROUPS$Four, METHODS[[key]]$keeps)
    as.numeric(jev$sensitivity_percent_ci_low) <= as.numeric(other$sensitivity_percent_ci_high) &&
      as.numeric(other$sensitivity_percent_ci_low) <= as.numeric(jev$sensitivity_percent_ci_high)
  }
  tag <- found("Six", "tag")
  others <- c(found("Six", "jev")$specificity, found("Six", "balanced")$specificity)
  cautious <- summarize_method(records, SIX_GROUPS$Six, keeps_by_score("1.16", CAUTIOUS_CUTOFF))
  bind_rows(
    checked("Six, percent fewer than balanced", fewer("Six", "balanced")),
    checked("Four, percent fewer than high filter", fewer("Four", "high")),
    checked("Four external, percent fewer than balanced", fewer("Four external", "balanced")),
    checked("Four, more specific than both filters", is_more_specific("Four")),
    checked("Two external, more specific than both filters", is_more_specific("Two external")),
    checked(
      "Four, sensitivity CIs overlap with both filters",
      is_overlapping("balanced") && is_overlapping("high")
    ),
    checked("tag has the highest specificity in six", all(tag$specificity > others)),
    checked("tag misses one in how many", sprintf("%.0f", tag$trials / tag$missed)),
    checked("cutoff 0.02, missed and retained", c(cautious$missed, cautious$retained)),
    checked(
      "cutoff 0.02 retains more than balanced",
      cautious$retained > found("Six", "balanced")$retained
    ),
    checked(
      "one decimal in the discussion",
      sprintf("%.1f", 100 * c(
        found("Six", "jev")$sensitivity, found("Six", "jev")$specificity,
        found("Six", "balanced")$sensitivity, found("Six", "balanced")$specificity
      ))
    )
  )
}

check_matched <- function(records) {
  six <- find_matched_cutoff(records, SIX_GROUPS$Six, METHODS$balanced$keeps)
  four <- find_matched_cutoff(records, SIX_GROUPS$Four, METHODS$high$keeps)
  every_matched <- unlist(map(TEXT_GROUPS, function(cohorts) {
    map_int(comparator_keys(cohorts), function(key) {
      find_matched_cutoff(records, cohorts, METHODS[[key]]$keeps)
    })
  }))
  bind_rows(
    checked("matched cutoffs: six balanced, four high", format_cutoff(c(six, four))),
    checked("every matched cutoff above 0.12", all(every_matched > RECOMMENDED_CUTOFF))
  )
}

# The 652 records without an abstract, and all of them retained regardless of score.
check_abstract_setting <- function(records) {
  retain_all <- function(rows) rows$has_abstract == "0" | METHODS$jev$keeps(rows)
  scored <- summarize_method(records, SIX_GROUPS$Six, METHODS$jev$keeps)
  retained_all <- summarize_method(records, SIX_GROUPS$Six, retain_all)
  balanced <- summarize_method(records, SIX_GROUPS$Six, METHODS$balanced$keeps)
  missing <- records %>% filter(has_abstract == "0")
  hedges <- records %>% filter(cohort == "Clinical Hedges")
  bind_rows(
    checked("percent without an abstract", percent_of(nrow(missing), nrow(records), 1)),
    checked("all retained: missed", retained_all$missed),
    checked("all retained: retained", retained_all$retained),
    checked(
      "all retained: sensitivity and specificity",
      format_percent(c(retained_all$sensitivity, retained_all$specificity))
    ),
    checked(
      "all retained: percent fewer than balanced",
      percent_of(balanced$retained - retained_all$retained, balanced$retained)
    ),
    checked("all retained: records added", retained_all$retained - scored$retained),
    checked(
      "Clinical Hedges, retained by the balanced filter", sum(METHODS$balanced$keeps(hedges))
    )
  )
}

# Pooled without the review of missed records, and Jev after the high-sensitivity filter.
check_other_analyses <- function(records) {
  before <- function(keeps, cohorts = SIX_GROUPS$Six) {
    summarize_method(records, cohorts, keeps, "before_missed_review_rct")
  }
  jev <- before(METHODS$jev$keeps)
  balanced <- before(METHODS$balanced$keeps)
  then_jev <- summarize_method(
    records, SIX_GROUPS$Four, \(rows) METHODS$high$keeps(rows) & METHODS$jev$keeps(rows)
  )
  bind_rows(
    checked("without review: Jev missed, RCT reports", c(jev$missed, jev$trials)),
    checked("without review: balanced missed", balanced$missed),
    checked(
      "without review: sensitivity of Jev and balanced",
      format_percent(c(jev$sensitivity, balanced$sensitivity))
    ),
    checked(
      "filter then Jev: sensitivity and specificity",
      format_percent(c(then_jev$sensitivity, then_jev$specificity))
    )
  )
}

# The weighted analysis of the reassessed records, stated without numbers in the paper.
check_weighted_claims <- function(records) {
  five <- records %>% filter(cohort %in% FIVE_DATASETS)
  rates <- function(cohorts, keeps) weighted_rates(five, cohorts, keeps)
  is_above <- function(cohorts, key) {
    all(rates(cohorts, METHODS$jev$keeps) > rates(cohorts, METHODS[[key]]$keeps))
  }
  retain_all <- function(rows) rows$has_abstract == "0" | METHODS$jev$keeps(rows)
  specificity <- function(keeps) rates(FIVE_DATASETS, keeps)[["specificity"]]
  bind_rows(
    checked("weighted: above balanced in both", is_above(FIVE_DATASETS, "balanced")),
    checked("weighted: above high filter in both", is_above(FIVE_DATASETS[1:3], "high")),
    checked(
      "weighted, all retained: less specific than balanced",
      specificity(retain_all) <= specificity(METHODS$balanced$keeps)
    )
  )
}

check_repository_counts <- function(records) {
  contributed_by_creat <- sum(records$cohort %in% CREAT_DATASETS)
  original_creat <- use_original_labels(records) %>% filter(cohort %in% CREAT_DATASETS)
  changes <- read_data("label_changes.csv")
  bind_rows(
    checked("datasets, external datasets", c(length(SIX_GROUPS$Six), length(EXTERNAL_GROUPS[[1]]))),
    checked("records in the two CREAT datasets", contributed_by_creat),
    checked("original CREAT RCT labels", sum(original_creat$corrected_rct == "1")),
    checked("open-license abstracts", nrow(read_data("open_license_abstracts.csv"))),
    checked("changes confirmed without blinding", sum(changes$when == "second look"))
  )
}

check_main_text <- function(records) {
  bind_rows(
    map(names(TEXT_GROUPS), \(group) check_rates(records, group)),
    check_comparisons(records), check_matched(records), check_abstract_setting(records),
    check_other_analyses(records), check_weighted_claims(records),
    check_repository_counts(records)
  )
}
