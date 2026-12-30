#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Read the labels of the thrombectomy dataset from your own download and join them to
#          our results. No title, abstract, label or classifier decision is written.
# Inputs:  The distributor's zip file, or Final_evaluation.xlsx taken from it
#          (https://doi.org/10.17632/2mnnrd7nwb.1, CC BY-NC 4.0);
#          data/{scores,thrombectomy_rows,label_changes}.csv.
# Outputs: Rows in memory only.
# Depends: utils/tables.R, tidyverse, digest, readxl.

#4. Constants -----
ZIP_SHA256 <- "cb6a0e40ee2cf33832cc632a293469b0b4c45bb5a1eb3665040dec6de0e63a5f"
WORKBOOK_SHA256 <- "c737ebf87f5af5cf663ba8da1872decfbf35b67fc6e5b2790b3897eaa76dd3dc"
WORKBOOK_NAME <- "Final_evaluation.xlsx"
# Titles that name a protocol, for one post hoc analysis of supplement S5.
PROTOCOL_TITLE <- regex("\\bprotocol|\\brationale\\b|\\bdesign of\\b|\\band design\\b",
  ignore_case = TRUE
)
# RCT-labeled records changed because they do not report one randomized trial or its secondary
# analysis. The other records changed from RCT to non-RCT are protocols.
NOT_ONE_TRIAL <- c(
  "35169030" = "pooled analysis of several trials",
  "39462241" = "analysis of a cohort study"
)
THROMBECTOMY_RECORDS <- 2230
THROMBECTOMY_LABELED_RCT <- 147
THROMBECTOMY_RCT_BEFORE_MISSED_REVIEW <- 123
THROMBECTOMY_FINAL_RCT <- 121

#5. Function definitions -----
hash_bytes <- function(bytes) digest::digest(bytes, algo = "sha256", serialize = FALSE)

read_bytes <- function(path) readBin(path, what = "raw", n = file.size(path))

extract_workbook <- function(zip_path) {
  listing <- utils::unzip(zip_path, list = TRUE)
  members <- listing %>% filter(basename(Name) == WORKBOOK_NAME)
  if (nrow(members) != 1) {
    stop(
      zip_path, ": expected one ", WORKBOOK_NAME, " in the zip file, found ", nrow(members)
    )
  }
  connection <- unz(zip_path, members$Name[[1]], open = "rb")
  on.exit(close(connection))
  readBin(connection, what = "raw", n = members$Length[[1]])
}

# The distributed workbook, after checking that it is the version used in the study.
read_workbook_bytes <- function(path, workbook_sha256 = WORKBOOK_SHA256) {
  if (str_ends(str_to_lower(path), fixed(".zip"))) {
    bytes <- extract_workbook(path)
    if (hash_bytes(read_bytes(path)) != ZIP_SHA256) {
      message(
        "Note: the SHA-256 of ", path, " differs from that of the study's zip file. ",
        "Checking the workbook in it."
      )
    }
  } else {
    bytes <- read_bytes(path)
  }
  if (hash_bytes(bytes) != workbook_sha256) {
    stop(path, " does not hold the version of ", WORKBOOK_NAME, " used in the study")
  }
  bytes
}

# One row for each row of the sheet. The header is row 1.
read_distributed_rows <- function(path) {
  workbook_copy <- tempfile(fileext = ".xlsx")
  on.exit(unlink(workbook_copy))
  writeBin(read_workbook_bytes(path), workbook_copy)
  sheet <- readxl::read_excel(
    workbook_copy,
    sheet = 1, col_types = "text", trim_ws = FALSE, .name_repair = "unique_quiet"
  )
  tibble(
    distributor_row = as.character(seq_len(nrow(sheet)) + 1L),
    title = replace_na(sheet$Title, ""),
    is_labeled_rct = sheet$Gold_Standard %in% "1",
    is_kept_by_classifier = sheet$Cochrane_decision %in% "1"
  )
}

# Our per-record results with the label as distributed and the labels of label_changes.csv.
# The title rule only serves the post hoc analysis of records left out by their title.
label_records <- function(records, distributed, changes) {
  listed <- changes %>% select(pmid, label_before, label_after, when)
  labeled <- records %>%
    left_join(distributed, by = "distributor_row") %>%
    left_join(listed, by = "pmid") %>%
    mutate(
      cohort = THROMBECTOMY,
      distributed_rct = if_else(is_labeled_rct, "1", "0"),
      corrected_rct = if_else(
        is.na(when), distributed_rct, if_else(label_after == "RCT", "1", "0")
      ),
      before_missed_review_rct =
        if_else(when %in% "review of missed records", distributed_rct, corrected_rct),
      has_protocol_title = str_detect(title, PROTOCOL_TITLE),
      classifier = if_else(is_kept_by_classifier, "1", "0")
    )
  mismatched <- labeled %>%
    filter(!is.na(when), (label_before == "RCT") != is_labeled_rct)
  if (nrow(mismatched) > 0) {
    stop(
      "Thrombectomy, PMID ", mismatched$pmid[[1]],
      ": label_changes.csv does not start from the distributed label"
    )
  }
  labeled %>%
    select(!c(title, is_labeled_rct, is_kept_by_classifier, label_before, label_after, when))
}

# Our per-record results with the row number of each record in the distributor's file.
read_our_thrombectomy_results <- function() {
  scored <- read_scores() %>% filter(dataset == THROMBECTOMY)
  read_data("thrombectomy_rows.csv") %>% left_join(scored, by = "pmid")
}

check_thrombectomy_counts <- function(records, changes) {
  found <- c(
    nrow(records), sum(records$distributed_rct == "1"),
    sum(records$before_missed_review_rct == "1"), sum(records$corrected_rct == "1")
  )
  expected <- c(
    THROMBECTOMY_RECORDS, THROMBECTOMY_LABELED_RCT, THROMBECTOMY_RCT_BEFORE_MISSED_REVIEW,
    THROMBECTOMY_FINAL_RCT
  )
  if (any(found != expected)) {
    stop(
      "Expected ", paste(expected, collapse = ", "), " records and RCT labels, found ",
      paste(found, collapse = ", ")
    )
  }
  if (!all(changes$pmid %in% records$pmid)) {
    stop("label_changes.csv lists thrombectomy records that are not in the dataset")
  }
}

# The records of the main analysis.
read_thrombectomy <- function(path) {
  changes <- read_data("label_changes.csv") %>% filter(dataset == THROMBECTOMY)
  records <- label_records(
    read_our_thrombectomy_results(), read_distributed_rows(path), changes
  )
  check_thrombectomy_counts(records, changes)
  records
}
