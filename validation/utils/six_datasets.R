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

use_distributed_thrombectomy <- function(records) {
  records %>%
    mutate(corrected_rct = if_else(cohort == THROMBECTOMY, distributed_rct, corrected_rct))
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

# AUC with corrected labels, with thrombectomy as distributed, and with every original label.
build_area_table <- function(records) {
  labelings <- list(
    "corrected" = records,
    "thrombectomy as distributed" = use_distributed_thrombectomy(records),
    "original" = use_original_labels(records)
  )
  imap(labelings, function(labeled, labels) {
    groups <- AUC_GROUPS
    # A grouping without thrombectomy does not change when only its labels do.
    if (labels == "thrombectomy as distributed") {
      groups <- keep(groups, \(cohorts) THROMBECTOMY %in% cohorts)
    }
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
  groups <- c(SIX_GROUPS, EXTERNAL_GROUPS["Four external"])
  imap(groups, function(cohorts, group) {
    settings <- pooled_settings(cohorts)
    labelings <- list(
      "corrected" = list(records, c(settings, corrected_only_settings(cohorts))),
      "original" = list(use_original_labels(records), settings),
      "original in thrombectomy only" = list(use_distributed_thrombectomy(records), settings)
    )
    imap(labelings, function(labeling, labels) {
      map(labeling[[2]], function(setting) {
        bind_cols(
          tibble(datasets = group, labels = labels, method = setting$name),
          describe_accuracy(labeling[[1]], cohorts, setting$keeps)
        )
      }) %>%
        bind_rows()
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

# Table S3: each dataset on its own, with corrected and original labels.
build_dataset_table <- function(records) {
  labelings <- list("corrected" = records, "original" = use_original_labels(records))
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
