#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate numbers of the paper on the thrombectomy dataset, its label changes and the
#          review of missed records (supplement S3 and S5).
# Inputs:  Records of the six datasets; your thrombectomy download; results/thrombectomy_*.csv.
# Outputs: Functions and constants only.
# Depends: utils/{tables,accuracy,thrombectomy,six_datasets,text_numbers}.R.

#4. Function definitions -----
check_thrombectomy_changes <- function(changes) {
  thrombectomy <- changes %>% filter(dataset == THROMBECTOMY)
  first_step <- thrombectomy %>% filter(when == "first review")
  bind_rows(
    checked("thrombectomy labels changed", nrow(thrombectomy)),
    checked("thrombectomy, confirmed in the first step", nrow(first_step)),
    checked("thrombectomy, protocols among them", sum(first_step$label_after == "non-RCT")),
    checked("thrombectomy, changed to RCT", sum(first_step$label_after == "RCT")),
    checked(
      "PMIDs of the pooled analysis and the cohort study",
      thrombectomy %>% filter(pmid %in% names(NOT_ONE_TRIAL)) %>% pull(pmid) %>% sort()
    )
  )
}

# The records of the last step: RCT reports that Jev or the balanced filter missed before it.
check_missed_review <- function(records) {
  missed <- records %>%
    filter(before_missed_review_rct == "1") %>%
    mutate(
      missed_by_jev = !METHODS$jev$keeps(pick(everything())),
      missed_by_balanced = !METHODS$balanced$keeps(pick(everything()))
    ) %>%
    filter(missed_by_jev | missed_by_balanced)
  relabeled <- missed %>% filter(corrected_rct == "0")
  by_jev <- relabeled$missed_by_jev
  by_balanced <- relabeled$missed_by_balanced
  bind_rows(
    checked("missed records reviewed", nrow(missed)),
    checked("missed records relabeled", nrow(relabeled)),
    checked("relabeled, missed by both", sum(by_jev & by_balanced)),
    checked("relabeled, missed by Jev only", sum(by_jev & !by_balanced)),
    checked("relabeled, missed by the balanced filter only", sum(!by_jev & by_balanced))
  )
}

# The thrombectomy dataset on its own (S3 and S5).
check_thrombectomy <- function(records, thrombectomy_path) {
  thrombectomy <- records %>% filter(cohort == THROMBECTOMY)
  labeled <- thrombectomy %>% filter(distributed_rct == "1")
  missed <- labeled %>% filter(!METHODS$jev$keeps(pick(everything())))
  relabeled <- labeled %>% filter(corrected_rct == "0")
  protocols <- relabeled %>% filter(!pmid %in% names(NOT_ONE_TRIAL))
  by_title <- protocols %>% filter(has_protocol_title)
  bind_rows(
    checked("thrombectomy records labeled RCT", nrow(labeled)),
    checked("labeled RCT and missed by Jev", nrow(missed)),
    checked("of those, protocols", sum(missed$pmid %in% protocols$pmid)),
    checked("labeled RCT and missed by the balanced filter", sum(!METHODS$balanced$keeps(labeled))),
    checked("labeled RCT and missed by the high filter", sum(!METHODS$high$keeps(labeled))),
    checked("labeled RCT and missed by the classifier", sum(labeled$classifier != "1")),
    checked("protocols", nrow(protocols)),
    checked("protocols removed by Jev", sum(!METHODS$jev$keeps(protocols))),
    checked("protocols kept by the balanced filter", sum(METHODS$balanced$keeps(protocols))),
    checked("protocols kept by the high filter", sum(METHODS$high$keeps(protocols))),
    checked("protocols found by title", nrow(by_title)),
    checked("records relabeled as non-RCT", nrow(relabeled)),
    checked("distributed rows", nrow(read_distributed_rows(thrombectomy_path))),
    check_planned_results(),
    check_corrected_results()
  )
}

# The classifier and Jev with the corrected labels (Discussion and S5).
check_corrected_results <- function() {
  corrected <- read_table(here::here("results", "thrombectomy_corrected_labels.csv"))
  rate_columns <- c(
    "rct_missed", "sensitivity_percent", "sensitivity_percent_ci_low",
    "sensitivity_percent_ci_high", "specificity_percent", "specificity_percent_ci_low",
    "specificity_percent_ci_high"
  )
  difference_columns <- c("difference_points", "difference_ci_low", "difference_ci_high")
  classifier <- corrected %>% filter(method == "Cochrane RCT Classifier")
  jev <- corrected %>% filter(method == "Jev 0.12")
  bind_rows(
    checked("corrected labels, classifier", unname(unlist(classifier[rate_columns]))),
    checked("corrected labels, Jev", unname(unlist(jev[rate_columns]))),
    checked(
      "corrected labels, difference from the classifier",
      unname(unlist(classifier[difference_columns]))
    )
  )
}

# Cells of the two files of the planned and post hoc analyses that the text quotes.
check_planned_results <- function() {
  planned <- read_table(here::here("results", "thrombectomy_planned.csv"))
  post_hoc <- read_table(here::here("results", "thrombectomy_without_protocols.csv"))
  columns <- c("difference_points", "difference_ci_low", "difference_ci_high")
  quote_difference <- function(rows) unname(unlist(rows[columns]))
  classifier <- planned %>% filter(method == "Cochrane RCT Classifier")
  left_out <- function(start, comparator) {
    post_hoc %>% filter(str_starts(records_analyzed, start), method == comparator)
  }
  without_all <- "Without all 29"
  without_protocols <- "Without all 27 protocols"
  without_titles <- "Without the 26"
  bind_rows(
    checked(
      "planned difference, balanced",
      quote_difference(planned %>% filter(method == "Cochrane balanced"))
    ),
    checked(
      "planned difference, high",
      quote_difference(planned %>% filter(method == "Cochrane high-sensitivity"))
    ),
    checked("planned difference, classifier", quote_difference(classifier)),
    checked("classifier specificity", classifier$specificity_percent),
    checked(
      "without all relabeled, balanced",
      quote_difference(left_out(without_all, "Cochrane balanced"))
    ),
    checked(
      "without all relabeled, high",
      quote_difference(left_out(without_all, "Cochrane high-sensitivity"))
    ),
    checked(
      "without protocols, balanced",
      quote_difference(left_out(without_protocols, "Cochrane balanced"))
    ),
    checked(
      "without those found by title, balanced",
      quote_difference(left_out(without_titles, "Cochrane balanced"))
    ),
    checked(
      "without all relabeled, classifier missed and RCT reports",
      unname(unlist(
        left_out(without_all, "Cochrane RCT Classifier")[c("rct_missed", "rct_kept")] %>%
          mutate(rct_kept = as.character(as.integer(rct_kept) + as.integer(rct_missed)))
      ))
    )
  )
}
