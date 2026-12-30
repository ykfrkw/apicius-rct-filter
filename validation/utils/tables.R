#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Read and write the CSV files and name the datasets.
# Inputs:  data/scores.csv; reference_local.csv, made by scripts/01_rebuild_reference.R.
# Outputs: Functions and constants only.
# Depends: tidyverse, here.

#4. Constants -----
FIVE_DATASETS <- c(
  "StudyTypeTeller", "Clinical Hedges", "Seven journals", "CREAT random", "CREAT cancer"
)
THROMBECTOMY <- "Thrombectomy"
UNCONDITIONED_GROUP <- "Three unconditioned"
DATASET_GROUPS <- list(
  "Five" = FIVE_DATASETS,
  "Three unconditioned" = FIVE_DATASETS[1:3],
  "Three external" = FIVE_DATASETS[3:5]
)

#5. Function definitions -----
# Every cell is read as text, so that values are compared and written exactly as stored.
read_table <- function(path) {
  readr::read_csv(
    path,
    col_types = readr::cols(.default = "c"), na = character(), trim_ws = FALSE,
    name_repair = "unique_quiet", progress = FALSE
  )
}

read_data <- function(name) read_table(here::here("data", name))

read_scores <- function() read_data("scores.csv")

write_result <- function(results, name) {
  readr::write_csv(results, here::here("results", name), na = "", eol = "\n")
}

# Final labels minus the changes of the last step, the review of missed records.
use_labels_before_missed_review <- function(records) {
  records %>% mutate(corrected_rct = before_missed_review_rct)
}

# Adds the columns of scores.csv that reference_local.csv does not carry.
read_reference <- function(path) {
  record_details <- read_scores() %>%
    select(cohort = dataset, pmid, rct_tag, medline, has_abstract)
  read_table(path) %>%
    left_join(record_details, by = c("cohort", "pmid"))
}
