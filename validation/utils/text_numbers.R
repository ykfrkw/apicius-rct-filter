#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate numbers given in the text of the paper (main text and supplement S1-S4).
#          `paper` is the number as printed there.
# Inputs:  Records of the six datasets; data/{label_changes,audit_weights}.csv.
# Outputs: Functions and constants only; each check returns rows of name, paper, computed.
# Depends: utils/{tables,accuracy,six_datasets}.R.

#4. Constants -----
CREAT_DATASETS <- c("CREAT random", "CREAT cancer")
VERSION_TEST_DATASETS <- c("Seven journals", CREAT_DATASETS)
PRIMARY_CUTOFF_1_14 <- 16
RULE_STEP_BELOW <- 4 # hundredths; the rule fixed before scoring with 1.16.0

#5. Function definitions -----
checked <- function(name, paper, computed) {
  tibble(name = name, paper = as.character(paper), computed = as.character(computed))
}

# Records of the given datasets that are labeled as RCTs in `label` and not retained.
count_missed <- function(records, cohorts, keeps, label = "corrected_rct") {
  in_group <- records %>% filter(cohort %in% cohorts)
  sum(in_group[[label]] == "1" & !keeps(in_group))
}

check_label_changes <- function() {
  changes <- read_data("label_changes.csv")
  five <- changes %>% filter(dataset != THROMBECTOMY)
  creat <- five %>% filter(dataset %in% CREAT_DATASETS)
  bind_rows(
    checked("labels changed in all", 184, nrow(changes)),
    checked("RCT to non-RCT", 159, sum(changes$label_after == "non-RCT")),
    checked("non-RCT to RCT", 25, sum(changes$label_after == "RCT")),
    checked("confirmed in the first review", 139, sum(changes$when == "first review")),
    checked("confirmed in the second look", 16, sum(changes$when == "second look")),
    checked("changed in five datasets", 155, nrow(five)),
    checked("five datasets, RCT to non-RCT", 130, sum(five$label_after == "non-RCT")),
    checked("CREAT, RCT to non-RCT", 120, sum(creat$label_after == "non-RCT")),
    checked("CREAT, non-RCT to RCT", 21, sum(creat$label_after == "RCT"))
  )
}

check_reassessed <- function(records) {
  reassessed <- records %>%
    semi_join(read_data("audit_weights.csv"), by = c("cohort", "pmid"))
  bind_rows(
    checked("records reassessed", 733, nrow(reassessed)),
    checked("corrected RCT reports among them", 158, sum(reassessed$corrected_rct == "1")),
    checked(
      "corrected RCT reports in five datasets", 1771,
      sum(records$corrected_rct == "1" & records$cohort %in% FIVE_DATASETS)
    )
  )
}

check_missing_abstracts <- function(records) {
  missing <- records %>% filter(has_abstract == "0")
  trials <- missing %>% filter(corrected_rct == "1")
  jev <- METHODS$jev$keeps
  balanced <- METHODS$balanced$keeps
  hedges <- records %>% filter(cohort == "Clinical Hedges")
  bind_rows(
    checked("records without an abstract", 652, nrow(missing)),
    checked("RCT reports without an abstract", 34, nrow(trials)),
    checked("missed by Jev", 5, sum(!jev(trials))),
    checked("missed by the balanced filter", 2, sum(!balanced(trials))),
    checked(
      "Clinical Hedges, retained with all of them", 608,
      sum(hedges$has_abstract == "0" | jev(hedges))
    )
  )
}

check_medline <- function(records) {
  tag <- METHODS$tag$keeps
  jev <- METHODS$jev$keeps
  balanced <- METHODS$balanced$keeps
  unindexed <- records %>% filter(medline == "0")
  unindexed_trials <- unindexed %>% filter(corrected_rct == "1")
  indexed_trials <- records %>% filter(medline == "1", corrected_rct == "1")
  bind_rows(
    checked("records without MEDLINE indexing", 1232, nrow(unindexed)),
    checked("tagged among them", 0, sum(tag(unindexed))),
    checked("RCT reports among them", 138, nrow(unindexed_trials)),
    checked("retained by Jev", 137, sum(jev(unindexed_trials))),
    checked("retained by the balanced filter", 127, sum(balanced(unindexed_trials))),
    checked("indexed RCT reports", 1751, nrow(indexed_trials)),
    checked("indexed, retained by the tag", 1613, sum(tag(indexed_trials))),
    checked("indexed, retained by Jev", 1741, sum(jev(indexed_trials))),
    checked("indexed, retained by the balanced filter", 1734, sum(balanced(indexed_trials)))
  )
}

check_original_group <- function(records, group_name, cohorts, expected) {
  methods <- METHODS[c("jev", "balanced", "high")[seq_along(expected$missed)]]
  missed <- map_dbl(methods, \(method) count_missed(records, cohorts, method$keeps))
  in_group <- records %>% filter(cohort %in% cohorts)
  bind_rows(
    checked(
      paste(group_name, "original RCT labels"), expected$trials,
      sum(in_group$corrected_rct == "1")
    ),
    checked(paste(group_name, "missed, original labels"), expected$missed, unname(missed))
  )
}

check_original_labels <- function(records) {
  original <- use_original_labels(records)
  missed_by_jev <- original %>% filter(corrected_rct == "1", !METHODS$jev$keeps(pick(everything())))
  now_other <- records %>%
    semi_join(missed_by_jev, by = c("cohort", "pmid")) %>%
    filter(corrected_rct == "0")
  # Is any cutoff at least as good as the balanced filter in both measures, in either CREAT set?
  balanced_rates <- map(CREAT_DATASETS, function(dataset) {
    pooled_rates(original, dataset, METHODS$balanced$keeps)
  })
  as_good <- map2_int(CREAT_DATASETS, balanced_rates, function(dataset_name, target) {
    in_dataset <- original %>% filter(cohort == dataset_name)
    sum(map_lgl(ALL_CUTOFFS, function(cutoff) {
      rates <- measure_rates(in_dataset, keeps_by_score("1.16", cutoff))
      all(rates >= target)
    }))
  })
  bind_rows(
    check_original_group(
      original, "Six datasets", SIX_GROUPS$Six,
      list(trials = 2023, missed = c(152, 37))
    ),
    check_original_group(
      original, "Four external", EXTERNAL_GROUPS[["Four external"]],
      list(trials = 1448, missed = c(140, 26))
    ),
    check_original_group(
      original, "Four without CREAT", SIX_GROUPS$Four,
      list(trials = 1139, missed = c(38, 17, 10))
    ),
    checked("of the 152, judged not RCT reports", 141, nrow(now_other)),
    checked("CREAT cutoffs matching the balanced filter in both", 0, sum(as_good))
  )
}

# Planned exact McNemar test of the two versions at 0.12.
count_discordant <- function(records, is_trial) {
  part <- records %>% filter(cohort %in% VERSION_TEST_DATASETS, (corrected_rct == "1") == is_trial)
  is_kept_old <- keeps_by_score("1.14", RECOMMENDED_CUTOFF)(part)
  is_kept_new <- keeps_by_score("1.16", RECOMMENDED_CUTOFF)(part)
  c(sum(is_kept_old & !is_kept_new), sum(is_kept_new & !is_kept_old))
}

check_versions <- function(records) {
  five <- records %>% filter(cohort %in% FIVE_DATASETS)
  trials <- count_discordant(records, is_trial = TRUE)
  others <- count_discordant(records, is_trial = FALSE)
  areas <- map_chr(c("1.14", "1.16"), function(version) {
    curve <- pROC::roc(
      response = as.integer(five$corrected_rct == "1"),
      predictor = as.numeric(five[[SCORE_COLUMNS[[version]]]]),
      levels = c(0L, 1L), direction = "<"
    )
    sprintf("%.3f", as.numeric(pROC::auc(curve)))
  })
  p_value <- function(counts) binom.test(counts[[1]], sum(counts))$p.value
  bind_rows(
    checked("AUC in five datasets, both versions", c("0.993", "0.993"), areas),
    checked("RCT reports retained by one version only", c(5, 1), trials),
    checked("McNemar P, RCT reports", "0.22", sprintf("%.2f", p_value(trials))),
    checked("other records retained by one version only", c(235, 38), others),
    checked("McNemar P below 0.001, other records", TRUE, p_value(others) < 0.001)
  )
}

# Highest cutoff at least as sensitive as the filter in the development datasets, separately and
# combined, with original and corrected labels, minus 0.04 (minimum 0.02).
apply_development_rule <- function(records, comparator) {
  development <- FIVE_DATASETS[1:2]
  groups <- list(development[[1]], development[[2]], development)
  labelings <- list(records, use_original_labels(records))
  cutoffs <- map(labelings, function(labeled) {
    map_int(groups, \(cohorts) find_matched_cutoff(labeled, cohorts, comparator))
  })
  max(min(unlist(cutoffs)) - RULE_STEP_BELOW, CAUTIOUS_CUTOFF)
}

# The 16 changes made without blinding, and the protocols of the thrombectomy dataset.
check_unblinded_changes <- function(records) {
  five <- records %>% filter(cohort %in% FIVE_DATASETS)
  jev <- METHODS$jev$keeps
  to_other <- five %>% filter(first_review_rct == "1", corrected_rct == "0")
  to_trial <- five %>% filter(first_review_rct == "0", corrected_rct == "1")
  missed_after_first_review <- function(keeps) sum(five$first_review_rct == "1" & !keeps(five))
  protocols <- records %>%
    filter(cohort == THROMBECTOMY, distributed_rct != corrected_rct) %>%
    filter(!pmid %in% names(NOT_ONE_TRIAL))
  bind_rows(
    checked("second look, RCT to non-RCT", 7, nrow(to_other)),
    checked("of those, missed by Jev", 7, sum(!jev(to_other))),
    checked("second look, non-RCT to RCT", 9, nrow(to_trial)),
    checked("of those, retained by Jev", 9, sum(jev(to_trial))),
    checked("missed by Jev before the second look", 18, missed_after_first_review(jev)),
    checked(
      "missed by the balanced filter before the second look", 28,
      missed_after_first_review(METHODS$balanced$keeps)
    ),
    checked("thrombectomy protocols", 27, nrow(protocols)),
    checked("protocols removed by Jev", 26, sum(!jev(protocols))),
    checked("protocols kept by the balanced filter", 27, sum(METHODS$balanced$keeps(protocols))),
    checked("protocols kept by the high-sensitivity filter", 27, sum(METHODS$high$keeps(protocols)))
  )
}

check_cutoffs <- function(records) {
  five <- records %>% filter(cohort %in% FIVE_DATASETS)
  original <- use_original_labels(records)
  at_primary <- map_chr(c("CREAT random", "CREAT cancer", "Seven journals"), function(dataset) {
    jev <- pooled_rates(original, dataset, keeps_by_score("1.14", PRIMARY_CUTOFF_1_14))
    filter_rates <- pooled_rates(original, dataset, METHODS$balanced$keeps)
    sprintf("%.1f vs %.1f", 100 * jev[["sensitivity"]], 100 * filter_rates[["sensitivity"]])
  })
  weighted <- c(
    find_matched_cutoff(five, FIVE_DATASETS, METHODS$balanced$keeps, weighted_rates),
    find_matched_cutoff(five, FIVE_DATASETS[1:3], METHODS$high$keeps, weighted_rates)
  )
  unweighted <- c(
    find_matched_cutoff(five, FIVE_DATASETS, METHODS$balanced$keeps),
    find_matched_cutoff(five, FIVE_DATASETS[1:3], METHODS$high$keeps)
  )
  # The development-stage numbers of supplement S1.1 that use the final question (Jev 1.14.0).
  teller <- original %>% filter(cohort == "StudyTypeTeller")
  no_miss_cutoff <- find_matched_cutoff(
    teller, "StudyTypeTeller", \(rows) rep(TRUE, nrow(rows)),
    version = "1.14"
  )
  no_miss_rates <- measure_rates(teller, keeps_by_score("1.14", no_miss_cutoff))
  hedges <- original %>% filter(cohort == "Clinical Hedges")
  hedges_curve <- pROC::roc(
    response = as.integer(hedges$corrected_rct == "1"),
    predictor = as.numeric(hedges$jev_1_14_0_score),
    levels = c(0L, 1L), direction = "<"
  )
  # Stated in validation/README.md, not in the paper.
  distributed <- use_distributed_thrombectomy(records)
  distributed_matched <- c(
    find_matched_cutoff(distributed, SIX_GROUPS$Six, METHODS$balanced$keeps),
    find_matched_cutoff(distributed, SIX_GROUPS$Four, METHODS$balanced$keeps),
    find_matched_cutoff(distributed, SIX_GROUPS$Four, METHODS$high$keeps)
  )
  rule <- map_dbl(METHODS[c("balanced", "high")], function(method) {
    apply_development_rule(records, method$keeps)
  })
  bind_rows(
    checked(
      "1.14.0 at 0.16 against the balanced filter, sensitivity",
      c("92.5 vs 98.1", "89.1 vs 97.0", "100.0 vs 99.3"), at_primary
    ),
    checked("weighted matched cutoffs", c(53, 31), weighted),
    checked("unweighted matched cutoffs", c(30, 18), unweighted),
    checked("cutoff of the rule fixed for 1.16.0", c(2, 2), unname(rule)),
    checked(
      "README: matched cutoffs, thrombectomy as distributed", c(6, 4, 3), distributed_matched
    ),
    checked(
      "StudyTypeTeller, specificity with no RCT missed", "96.9",
      sprintf("%.1f", 100 * no_miss_rates[["specificity"]])
    ),
    checked(
      "Clinical Hedges, AUC of the final question", "0.988",
      sprintf("%.3f", as.numeric(pROC::auc(hedges_curve)))
    )
  )
}
