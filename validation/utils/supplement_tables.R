#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Matched cutoffs for every label version, counts by index status and abstract, and
#          each dataset with its original labels.
# Inputs:  Records of the six datasets.
# Outputs: Functions and constants only.
# Depends: utils/{tables,accuracy,six_datasets}.R.

#4. Constants -----
SUBGROUPS <- list(
  "indexed in MEDLINE" = list(column = "medline", value = "1"),
  "not indexed in MEDLINE" = list(column = "medline", value = "0"),
  "with an abstract" = list(column = "has_abstract", value = "1"),
  "without an abstract" = list(column = "has_abstract", value = "0")
)

#5. Function definitions -----
# For each comparator filter, the highest cutoff at which Jev is at least as sensitive.
build_matched_cutoff_table <- function(records) {
  groups <- c(SIX_GROUPS, EXTERNAL_GROUPS)
  imap(label_versions(records), function(labeled, labels) {
    imap(groups, function(cohorts, group) {
      map(comparator_keys(cohorts), function(key) {
        cutoff <- find_matched_cutoff(labeled, cohorts, METHODS[[key]]$keeps)
        bind_cols(
          tibble(
            datasets = group, labels = labels, comparator = METHODS[[key]]$name,
            cutoff = format_cutoff(cutoff)
          ),
          describe_accuracy(labeled, cohorts, keeps_by_score("1.16", cutoff))
        )
      }) %>%
        bind_rows()
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

describe_subgroup <- function(records, cohorts, leading) {
  keys <- c("tag", comparator_keys(cohorts), "jev")
  map(METHODS[keys], function(setting) {
    bind_cols(
      leading,
      tibble(method = setting$name),
      describe_accuracy(records, cohorts, setting$keeps)
    )
  }) %>%
    bind_rows()
}

# A rate is left empty where a subgroup holds no record to measure it in.
build_subgroup_table <- function(records) {
  groups <- c(SIX_GROUPS, EXTERNAL_GROUPS)
  imap(label_versions(records), function(labeled, labels) {
    imap(groups, function(cohorts, group) {
      imap(SUBGROUPS, function(subgroup, name) {
        in_subgroup <- labeled %>% filter(.data[[subgroup$column]] == subgroup$value)
        leading <- tibble(datasets = group, labels = labels, subgroup = name)
        describe_subgroup(in_subgroup, cohorts, leading)
      }) %>%
        bind_rows()
    }) %>%
      bind_rows()
  }) %>%
    bind_rows() %>%
    mutate(across(everything(), \(cells) if_else(cells == "NaN", "", cells)))
}

build_original_dataset_table <- function(records) {
  original <- use_original_labels(records)
  map(SIX_GROUPS$Six, function(dataset_name) {
    in_dataset <- original %>% filter(cohort == dataset_name)
    settings <- map(c(RECOMMENDED_CUTOFF, CAUTIOUS_CUTOFF), function(cutoff) {
      list(name = "Jev", cutoff = format_cutoff(cutoff), keeps = keeps_by_score("1.16", cutoff))
    })
    settings <- c(settings, METHODS[comparator_keys(dataset_name)])
    map(settings, function(setting) {
      bind_cols(
        tibble(dataset = dataset_name, method = setting$name, cutoff = setting$cutoff),
        describe_accuracy(in_dataset, dataset_name, setting$keeps)
      )
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}
