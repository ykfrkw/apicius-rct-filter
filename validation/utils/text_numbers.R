#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate numbers given in the text of the supplement (S1, S3 and S4).
# Inputs:  Records of the six datasets; data/{label_changes,audit_weights}.csv.
# Outputs: Functions and constants only; each check returns rows of name and computed value.
# Depends: utils/{tables,accuracy,six_datasets}.R.

#4. Constants -----
CREAT_DATASETS <- c("CREAT random", "CREAT cancer")
VERSION_TEST_DATASETS <- c("Seven journals", CREAT_DATASETS)
PRIMARY_CUTOFF_1_14 <- 16
RULE_STEP_BELOW <- 4 # hundredths; the rule fixed before scoring with 1.16.0

#5. Function definitions -----
# Several values under one name are numbered in order. The numbers as printed in the paper are in
# tests/paper/text_numbers.csv.
checked <- function(name, computed) {
  if (length(computed) > 1) {
    name <- paste0(name, " [", seq_along(computed), "]")
  }
  tibble(name = name, computed = as.character(computed))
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
    checked("labels changed in all", nrow(changes)),
    checked("RCT to non-RCT", sum(changes$label_after == "non-RCT")),
    checked("non-RCT to RCT", sum(changes$label_after == "RCT")),
    checked("confirmed in the first review", sum(changes$when == "first review")),
    checked("confirmed in the second look", sum(changes$when == "second look")),
    checked("changed in five datasets", nrow(five)),
    checked("five datasets, RCT to non-RCT", sum(five$label_after == "non-RCT")),
    checked("CREAT, RCT to non-RCT", sum(creat$label_after == "non-RCT")),
    checked("CREAT, non-RCT to RCT", sum(creat$label_after == "RCT")),
    checked("changed in the first step", sum(changes$when != "review of missed records")),
    checked(
      "changed in the review of missed records",
      sum(changes$when == "review of missed records")
    ),
    checked("confirmed in the first review, five datasets", sum(five$when == "first review")),
    check_thrombectomy_changes(changes)
  )
}

check_reassessed <- function(records) {
  reassessed <- records %>%
    semi_join(read_data("audit_weights.csv"), by = c("cohort", "pmid"))
  bind_rows(
    checked("records reassessed", nrow(reassessed)),
    checked("corrected RCT reports among them", sum(reassessed$corrected_rct == "1")),
    checked(
      "corrected RCT reports in five datasets",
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
    checked("records without an abstract", nrow(missing)),
    checked("RCT reports without an abstract", nrow(trials)),
    checked("missed by Jev", sum(!jev(trials))),
    checked("missed by the balanced filter", sum(!balanced(trials))),
    checked(
      "Clinical Hedges, retained with all of them",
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
    checked("records without MEDLINE indexing", nrow(unindexed)),
    checked("tagged among them", sum(tag(unindexed))),
    checked("RCT reports among them", nrow(unindexed_trials)),
    checked("retained by Jev", sum(jev(unindexed_trials))),
    checked("retained by the balanced filter", sum(balanced(unindexed_trials))),
    checked("indexed RCT reports", nrow(indexed_trials)),
    checked("indexed, retained by the tag", sum(tag(indexed_trials))),
    checked("indexed, retained by Jev", sum(jev(indexed_trials))),
    checked("indexed, retained by the balanced filter", sum(balanced(indexed_trials)))
  )
}

check_original_group <- function(records, group_name, cohorts) {
  keys <- c("jev", comparator_keys(cohorts))
  missed <- map_dbl(METHODS[keys], \(method) count_missed(records, cohorts, method$keeps))
  in_group <- records %>% filter(cohort %in% cohorts)
  bind_rows(
    checked(paste(group_name, "original RCT labels"), sum(in_group$corrected_rct == "1")),
    checked(paste(group_name, "missed, original labels:", keys), unname(missed))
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
    check_original_group(original, "Six datasets", SIX_GROUPS$Six),
    check_original_group(original, "Four external", EXTERNAL_GROUPS[["Four external"]]),
    check_original_group(original, "Four without CREAT", SIX_GROUPS$Four),
    checked("missed by Jev with original labels, changed to non-RCT", nrow(now_other)),
    checked("CREAT cutoffs matching the balanced filter in both", sum(as_good))
  )
}

# Planned exact McNemar test of the two versions at 0.12.
count_discordant <- function(records, is_trial) {
  part <- records %>% filter(cohort %in% VERSION_TEST_DATASETS, (corrected_rct == "1") == is_trial)
  is_kept_old <- keeps_by_score("1.14", RECOMMENDED_CUTOFF)(part)
  is_kept_new <- keeps_by_score("1.16", RECOMMENDED_CUTOFF)(part)
  c(sum(is_kept_old & !is_kept_new), sum(is_kept_new & !is_kept_old))
}

count_versions <- function(records) {
  groups <- list(
    "five datasets" = FIVE_DATASETS, "seven journals and CREAT" = VERSION_TEST_DATASETS
  )
  labels <- c("final" = "corrected_rct", "without review" = "before_missed_review_rct")
  imap(labels, function(label_column, labeling) {
    imap(groups, function(cohorts, group) {
      in_group <- records %>% filter(cohort %in% cohorts)
      per_version <- map(c("1.14", "1.16"), function(version) {
        keeps <- keeps_by_score(version, RECOMMENDED_CUTOFF)
        c(
          count_missed(records, cohorts, keeps, label_column),
          sum(in_group[[label_column]] == "1"), sum(keeps(in_group))
        )
      })
      checked(
        paste0("versions, ", group, ", ", labeling, ": missed, RCT reports, retained"),
        unlist(per_version)
      )
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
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
    count_versions(records),
    checked("AUC in five datasets, both versions", areas),
    checked("RCT reports retained by one version only", trials),
    checked("McNemar P, RCT reports", sprintf("%.2f", p_value(trials))),
    checked("other records retained by one version only", others),
    checked("McNemar P below 0.001, other records", p_value(others) < 0.001)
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

# The 16 changes made without blinding.
check_unblinded_changes <- function(records) {
  five <- records %>% filter(cohort %in% FIVE_DATASETS)
  jev <- METHODS$jev$keeps
  to_other <- five %>% filter(first_review_rct == "1", before_missed_review_rct == "0")
  to_trial <- five %>% filter(first_review_rct == "0", before_missed_review_rct == "1")
  bind_rows(
    checked("second look, RCT to non-RCT", nrow(to_other)),
    checked("of those, missed by Jev", sum(!jev(to_other))),
    checked("second look, non-RCT to RCT", nrow(to_trial)),
    checked("of those, retained by Jev", sum(jev(to_trial)))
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
  hedges_filter <- pooled_rates(original, "Clinical Hedges", METHODS$balanced$keeps)
  hedges_curve <- pROC::roc(
    response = as.integer(hedges$corrected_rct == "1"),
    predictor = as.numeric(hedges$jev_1_14_0_score),
    levels = c(0L, 1L), direction = "<"
  )
  rule <- map_dbl(METHODS[c("balanced", "high")], function(method) {
    apply_development_rule(records, method$keeps)
  })
  bind_rows(
    checked(
      "1.14.0 at 0.16 against the balanced filter, sensitivity", at_primary
    ),
    checked("weighted matched cutoffs", weighted),
    checked("unweighted matched cutoffs", unweighted),
    checked("cutoff of the rule fixed for 1.16.0", unname(rule)),
    checked(
      "StudyTypeTeller, specificity with no RCT missed",
      sprintf("%.1f", 100 * no_miss_rates[["specificity"]])
    ),
    checked(
      "Clinical Hedges, balanced filter with original labels",
      sprintf("%.1f", 100 * unname(hedges_filter))
    ),
    checked(
      "Clinical Hedges, AUC of the final question",
      sprintf("%.3f", as.numeric(pROC::auc(hedges_curve)))
    )
  )
}
