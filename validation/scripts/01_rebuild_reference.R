#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Rebuild the reference labels on your computer from the original research datasets.
# Inputs:  The source files (downloaded with --download, or placed in the source folder);
#          data/{scores,label_changes,audit_weights,study_type_teller_title_keys}.csv.
# Outputs: reference_local.csv: original and corrected labels, scores, filter decisions and
#          weights. For local use only. No model is called.
# Depends: scripts/00_prepare.R, utils/sources.R.
# Usage:   Rscript scripts/01_rebuild_reference.R [--download]

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "sources.R"))

#5. Constants -----
SOURCE_FOLDER <- here::here("original_sources")
REFERENCE_FILE <- here::here("reference_local.csv")
# Records, original RCT labels, and SHA-256 of the sorted "pmid,label" lines.
FROZEN_LABELS <- tribble(
  ~dataset, ~record_count, ~rct_count, ~sha256,
  "StudyTypeTeller", 2547, 144, "efdeb7350b14f5b1264fffd40d2b0801acf7b9afe7ebffa374aa413855f56b3e",
  "Clinical Hedges", 926, 431, "aa4232a82b5f1dafb7b37e7203bc9891706ba027633290532071b6a3107631cd",
  "Seven journals", 892, 417, "222a20003006c10f743b1cd00e896f7cd3b5cdc8251698820d8b8e4e61bd19f5",
  "CREAT random", 4995, 617, "b5cceaea6d32f27c121599d415faa92e5bd7fef0e708421df0128f509c47122b",
  "CREAT cancer", 4459, 267, "a95c868099d158b6d86cbad608069953ce1d5c697695727e18fe22ab4ea1c709"
)
LABEL_NAMES <- c("1" = "RCT", "0" = "non-RCT")
FIRST_REVIEW_CHANGES <- 139
CHANGES_BEFORE_MISSED_REVIEW <- 155
FINAL_CHANGES <- 164

#6. Function definitions -----
# One label for every record, identical to the labels used in the study.
check_labels <- function(dataset_name, records, found) {
  frozen <- FROZEN_LABELS %>% filter(dataset == dataset_name)
  single_labels <- found %>%
    distinct(pmid, label) %>%
    group_by(pmid) %>%
    filter(n() == 1, label %in% c("0", "1")) %>%
    ungroup()
  labeled <- records %>%
    left_join(single_labels, by = "pmid") %>%
    arrange(as.integer(pmid))
  unclear <- labeled %>% filter(is.na(label))
  if (nrow(unclear) > 0) {
    stop(
      dataset_name, ": no single source label for ", nrow(unclear),
      " records, for example PMID ", unclear$pmid[[1]]
    )
  }
  label_lines <- paste0(labeled$pmid, ",", labeled$label, "\n", collapse = "")
  is_same <- hash_text(label_lines) == frozen$sha256 &&
    nrow(labeled) == frozen$record_count &&
    sum(labeled$label == "1") == frozen$rct_count
  if (!is_same) {
    stop(dataset_name, ": the rebuilt labels differ from those used in the study")
  }
  message(
    dataset_name, ": ", frozen$record_count, " records, ", frozen$rct_count,
    " original RCT labels, same as in the study"
  )
  labeled
}

# Adds the final label, the label after the first review only, and the label before the review of
# missed records.
apply_label_changes <- function(labeled) {
  # The thrombectomy rows of label_changes.csv are applied by utils/thrombectomy.R.
  changes <- read_data("label_changes.csv") %>%
    filter(dataset != THROMBECTOMY) %>%
    select(dataset, pmid, label_before, label_after, when)
  joined <- labeled %>% left_join(changes, by = c("dataset", "pmid"))
  mismatched <- joined %>%
    filter(!is.na(when), label_before != unname(LABEL_NAMES[label]))
  if (nrow(mismatched) > 0) {
    stop(
      mismatched$dataset[[1]], ", PMID ", mismatched$pmid[[1]],
      ": label_changes.csv does not start from the source label"
    )
  }
  joined %>%
    mutate(
      corrected_rct = if_else(
        is.na(when), label, if_else(label_after == "RCT", "1", "0")
      ),
      first_review_rct = if_else(when %in% "first review", corrected_rct, label),
      before_missed_review_rct =
        if_else(when %in% "review of missed records", label, corrected_rct)
    )
}

check_change_counts <- function(reference) {
  changed <- c(
    sum(reference$original_rct != reference$first_review_rct),
    sum(reference$original_rct != reference$before_missed_review_rct),
    sum(reference$original_rct != reference$corrected_rct)
  )
  expected <- c(FIRST_REVIEW_CHANGES, CHANGES_BEFORE_MISSED_REVIEW, FINAL_CHANGES)
  if (any(changed != expected)) {
    stop(
      "Expected ", paste(expected, collapse = ", "), " changed labels, found ",
      paste(changed, collapse = ", ")
    )
  }
}

rebuild_reference <- function(may_download) {
  dir.create(SOURCE_FOLDER, showWarnings = FALSE)
  walk(names(SOURCE_FILES), fetch_source, SOURCE_FOLDER, may_download)
  records <- read_scores() %>%
    filter(dataset %in% FIVE_DATASETS) %>%
    split(~ factor(dataset, levels = FIVE_DATASETS))
  found <- list(
    "StudyTypeTeller" = read_study_type_teller(SOURCE_FOLDER, records[["StudyTypeTeller"]]),
    "Clinical Hedges" = read_clinical_hedges(SOURCE_FOLDER),
    "Seven journals" = read_seven_journals(SOURCE_FOLDER, records[["Seven journals"]]),
    "CREAT random" = read_creat(SOURCE_FOLDER, "random"),
    "CREAT cancer" = read_creat(SOURCE_FOLDER, "cancer")
  )
  weights <- read_data("audit_weights.csv") %>% rename(dataset = cohort)
  reference <- FIVE_DATASETS %>%
    map(\(name) check_labels(name, records[[name]], found[[name]])) %>%
    bind_rows() %>%
    apply_label_changes() %>%
    left_join(weights, by = c("dataset", "pmid")) %>%
    mutate(across(c(sample_weight, cohort_weight), \(weight) replace_na(weight, ""))) %>%
    select(
      cohort = dataset, pmid, original_rct = label, corrected_rct, first_review_rct,
      before_missed_review_rct,
      jev_1_14_0_score, jev_1_16_0_score, balanced, high_sensitivity,
      sample_weight, cohort_weight
    )
  check_change_counts(reference)
  readr::write_csv(reference, REFERENCE_FILE, eol = "\n")
  message(
    "Wrote ", nrow(reference), " records with ", FINAL_CHANGES,
    " corrected labels. Keep this file on your computer."
  )
}

#7. Executed statements -----
rebuild_reference(may_download = "--download" %in% commandArgs(trailingOnly = TRUE))
