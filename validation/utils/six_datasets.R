#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Groups, methods and tables of the six datasets pooled.
# Inputs:  reference_local.csv; your thrombectomy download; data/scores.csv.
# Outputs: Functions and constants only.
# Depends: utils/{tables,accuracy,thrombectomy}.R.

#4. Constants -----
SIX_GROUPS <- list(
  "Six" = c(FIVE_DATASETS, THROMBECTOMY),
  "Four" = c(FIVE_DATASETS[1:3], THROMBECTOMY)
)
# Without the two datasets used to develop the question.
EXTERNAL_GROUPS <- list(
  "Four external" = c(FIVE_DATASETS[3:5], THROMBECTOMY),
  "Two external" = c(FIVE_DATASETS[3], THROMBECTOMY)
)
AUC_GROUPS <- c(SIX_GROUPS, EXTERNAL_GROUPS, list("Two development" = FIVE_DATASETS[1:2]))
METHODS <- list(
  tag = list(name = "PubMed RCT tag", cutoff = "", keeps = keeps_by_filter("rct_tag")),
  balanced = list(name = "Cochrane balanced", cutoff = "", keeps = keeps_by_filter("balanced")),
  high = list(
    name = "Cochrane high-sensitivity filter", cutoff = "",
    keeps = keeps_by_filter("high_sensitivity")
  ),
  jev = list(
    name = "Jev (recommended)", cutoff = format_cutoff(RECOMMENDED_CUTOFF),
    keeps = keeps_by_score("1.16", RECOMMENDED_CUTOFF)
  )
)
MATCHED_NAMES <- c(
  balanced = "Jev (matched to balanced)", high = "Jev (matched to high-sensitivity filter)"
)

#5. Function definitions -----
# The six datasets with corrected labels: the five, then thrombectomy.
read_six_datasets <- function(reference_path, thrombectomy_path) {
  bind_rows(read_reference(reference_path), read_thrombectomy(thrombectomy_path))
}

# The high-sensitivity filter cannot be evaluated in the CREAT datasets.
comparator_keys <- function(cohorts) {
  if (any(str_starts(cohorts, "CREAT"))) "balanced" else c("balanced", "high")
}

use_original_labels <- function(records) {
  records %>%
    mutate(corrected_rct = if_else(cohort == THROMBECTOMY, distributed_rct, original_rct))
}

# The label versions reported side by side.
label_versions <- function(records) {
  list(
    "corrected" = records,
    "without the review of missed records" = use_labels_before_missed_review(records),
    "original" = use_original_labels(records)
  )
}

method_row <- function(records, cohorts, setting, leading) {
  bind_cols(
    leading,
    tibble(method = setting$name, cutoff = setting$cutoff),
    describe_accuracy(records, cohorts, setting$keeps)
  )
}

# Table 1 (SIX_GROUPS) and Table 2 (EXTERNAL_GROUPS).
build_accuracy_table <- function(records, groups) {
  imap(groups, function(cohorts, group) {
    fixed <- METHODS[c("tag", comparator_keys(cohorts), "jev")]
    matched <- map(comparator_keys(cohorts), function(key) {
      cutoff <- find_matched_cutoff(records, cohorts, METHODS[[key]]$keeps)
      list(
        name = MATCHED_NAMES[[key]], cutoff = format_cutoff(cutoff),
        keeps = keeps_by_score("1.16", cutoff)
      )
    })
    map(c(fixed, matched), \(method) {
      method_row(records, cohorts, method, tibble(datasets = group))
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

measure_area <- function(records) {
  is_trial <- records$corrected_rct == "1"
  curve <- pROC::roc(
    response = as.integer(is_trial),
    predictor = as.numeric(records[[SCORE_COLUMNS[["1.16"]]]]),
    levels = c(0L, 1L), direction = "<"
  )
  interval <- as.numeric(pROC::ci.auc(curve, method = "delong"))
  tibble(
    records = as.character(nrow(records)),
    rct_reports = as.character(sum(is_trial)),
    auc = sprintf("%.5f", as.numeric(pROC::auc(curve))),
    auc_ci_low = sprintf("%.5f", interval[[1]]),
    auc_ci_high = sprintf("%.5f", interval[[3]])
  )
}

# AUC of every pooled group and every dataset, with each label version.
build_area_table <- function(records) {
  groups <- c(AUC_GROUPS, set_names(as.list(SIX_GROUPS$Six), SIX_GROUPS$Six))
  imap(label_versions(records), function(labeled, labels) {
    imap(groups, function(cohorts, group) {
      bind_cols(
        tibble(datasets = group, labels = labels),
        measure_area(labeled %>% filter(cohort %in% cohorts))
      )
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

pooled_settings <- function(cohorts) {
  cautious <- list(
    name = "Jev 0.02", cutoff = "", keeps = keeps_by_score("1.16", CAUTIOUS_CUTOFF)
  )
  recommended <- list(name = "Jev 0.12", cutoff = "", keeps = METHODS$jev$keeps)
  c(list(recommended, cautious), METHODS[comparator_keys(cohorts)])
}

# Jev with records without an abstract retained, and Jev after the high-sensitivity filter.
corrected_only_settings <- function(cohorts) {
  recommended <- METHODS$jev$keeps
  always_retained <- list(
    name = "Jev 0.12, no abstract: always retained",
    keeps = \(rows) rows$has_abstract == "0" | recommended(rows)
  )
  if (!"high" %in% comparator_keys(cohorts)) {
    return(list(always_retained))
  }
  after_filter <- list(
    name = "High-sensitivity filter, then Jev 0.12",
    keeps = \(rows) METHODS$high$keeps(rows) & recommended(rows)
  )
  list(always_retained, after_filter)
}

# Other labels, a cutoff of 0.02, records without an abstract, and Jev after the filter.
build_pooled_sensitivity_table <- function(records) {
  groups <- c(SIX_GROUPS, EXTERNAL_GROUPS)
  imap(groups, function(cohorts, group) {
    imap(label_versions(records), function(labeled, labels) {
      settings <- pooled_settings(cohorts)
      if (labels != "original") {
        settings <- c(settings, corrected_only_settings(cohorts))
      }
      map(settings, function(setting) {
        bind_cols(
          tibble(datasets = group, labels = labels, method = setting$name),
          describe_accuracy(labeled, cohorts, setting$keeps)
        )
      }) %>%
        bind_rows()
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

# Table S3: each dataset on its own, with each label version.
build_dataset_table <- function(records) {
  labelings <- label_versions(records)
  map(SIX_GROUPS$Six, function(dataset_name) {
    keys <- c("tag", comparator_keys(dataset_name), "jev")
    imap(labelings, function(labeled, labels) {
      in_dataset <- labeled %>% filter(cohort == dataset_name)
      indexed <- as.character(sum(in_dataset$medline == "1"))
      map(METHODS[keys], function(setting) {
        bind_cols(
          tibble(dataset = dataset_name, labels = labels, method = setting$name, indexed = indexed),
          describe_accuracy(in_dataset, dataset_name, setting$keeps)
        )
      }) %>%
        bind_rows()
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}
