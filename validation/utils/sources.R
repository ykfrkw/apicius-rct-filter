#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Fetch the source files of the five datasets and read their labels.
# Inputs:  Public addresses, or files already in the source folder; data/*.csv.
# Outputs: Functions and constants only.
# Depends: tidyverse, digest, curl, jsonlite, readxl, stringi.

#4. Constants -----
GITHUB <- "https://raw.githubusercontent.com"
STUDY_TYPE_TELLER <- paste0(
  GITHUB, "/Ineichen-Group/StudyTypeTeller/dde3d518eb69c15bbc13586f6671a10bcdb1cb96",
  "/data/prodigy/annotated_output/final"
)
CREAT <- paste0(
  GITHUB, "/RuringQinXuan/RCT_recognition_lightgbm/a13bffcdadea5fd41ad3077064f280098cb4db4e/data"
)
SEVEN_JOURNALS <- paste0(
  GITHUB, "/windisch-paul/oncology_pipeline/741d7f85015d2e2170b8af1cce29a55720979440"
)
ROBOTSEARCH <- paste0(
  GITHUB, "/ijmarshall/robotsearch/0afc42b8186ddaaca5a05c9024b99ec31f6bb05a/robotsearch/data/rct"
)
# Accepted SHA-256. The seven-journal files are accepted in two versions with the same labels:
# the first is the GitHub copy, the second is Zenodo release 12737176
# (https://doi.org/10.5281/zenodo.12737176).
SOURCE_FILES <- list(
  "full_enriched_dataset_2696.csv" = list(
    folder = STUDY_TYPE_TELLER,
    sha256 = "8013115227b85c49ea43dcf14ab5cc60d4792d3e33da146c541d0fdaf67fe0a2"
  ),
  "pubmed_expected.json" = list(
    folder = ROBOTSEARCH,
    sha256 = "4dfd6e5382b736d30f474807fb2d559821c7c1513fa6ef7a0a329cde97049627"
  ),
  "CREAT_random.xlsx" = list(
    folder = CREAT,
    sha256 = "f677c61927a7f4fbdc438ca008e1233b35f110cc5f1cd33b8d2e71aadc9f7ccf"
  ),
  "CREAT_cancer.xlsx" = list(
    folder = CREAT,
    sha256 = "46dfa40164d96c7db82218e15fe2325bd273ce5ce96a43264b74382e040a7f22"
  ),
  "rct_oncology_train.csv" = list(
    folder = SEVEN_JOURNALS,
    sha256 = c(
      "4d90bb413eef3b6f866ce6a6df66710506e06088599ffb3315caf677d147e5e5",
      "41efffcc1346f64e8f3d7c021fa79fc20c40624eead12c468cfe15774a7ef171"
    )
  ),
  "rct_oncology_test.csv" = list(
    folder = SEVEN_JOURNALS,
    sha256 = c(
      "74f967411ad74c2d121ae3b1c2d34ba599c8baf2ce364b916b4a782852815749",
      "b9871ba861ab67394ef9f3ce6915d2764f7cbc889a30b583243f467bea29f68d"
    )
  )
)
STUDY_TYPES_RCT <- c("Human-RCT-drug-intervention", "Human-RCT-non-drug-intervention")
STUDY_TYPES_AMBIGUOUS <- c("Clinical-study-protocol", "Human-RCT-non-intervention", "")
CREAT_LABEL_COLUMN <- 17
# Limits on connecting and on a stalled transfer; a slow but moving download is not cut off.
CONNECT_TIMEOUT_SECONDS <- 30
LOW_SPEED_BYTES_PER_SECOND <- 1000
LOW_SPEED_SECONDS <- 60

#5. Function definitions -----
hash_text <- function(text) digest::digest(text, algo = "sha256", serialize = FALSE)

hash_file <- function(path) digest::digest(file = path, algo = "sha256")

fetch_source <- function(file_name, source_folder, may_download) {
  path <- file.path(source_folder, file_name)
  address <- paste0(SOURCE_FILES[[file_name]]$folder, "/", file_name)
  if (!file.exists(path) && may_download) {
    handle <- curl::new_handle(
      connecttimeout = CONNECT_TIMEOUT_SECONDS, low_speed_limit = LOW_SPEED_BYTES_PER_SECOND,
      low_speed_time = LOW_SPEED_SECONDS, failonerror = TRUE
    )
    curl::curl_download(url = address, destfile = path, mode = "wb", handle = handle)
  }
  if (!file.exists(path)) {
    stop("Missing: ", path, ". Add --download, or save it from ", address)
  }
  if (!hash_file(path) %in% SOURCE_FILES[[file_name]]$sha256) {
    stop(path, " is not the version used in the study. Its source is ", address)
  }
}

hash_title <- function(titles) {
  plain_titles <- stringi::stri_trans_nfkd(titles) %>%
    str_remove_all("[^\\x00-\\x7F]") %>%
    str_to_lower(locale = "en") %>%
    str_replace_all("[^a-z0-9]+", " ") %>%
    str_trim()
  map_chr(plain_titles, hash_text) %>% str_sub(end = 16)
}

# Every reader returns one row per source label: pmid, label ("1", "0" or "ambiguous").
# Matches on PMID, or on the title where the source has no PMID.
read_study_type_teller <- function(source_folder, records) {
  # Only titles that belong to exactly one of our records are listed.
  title_keys <- read_data("study_type_teller_title_keys.csv")
  read_table(file.path(source_folder, "full_enriched_dataset_2696.csv")) %>%
    mutate(
      title_match = title_keys$pmid[match(hash_title(title), title_keys$title_key)],
      pmid = if_else(str_detect(pmid, "^[0-9]+$"), pmid, title_match),
      label = case_when(
        accepted_label %in% STUDY_TYPES_AMBIGUOUS ~ "ambiguous",
        accepted_label %in% STUDY_TYPES_RCT ~ "1",
        .default = "0"
      )
    ) %>%
    filter(pmid %in% records$pmid) %>%
    select(pmid, label)
}

read_clinical_hedges <- function(source_folder) {
  groups <- jsonlite::fromJSON(
    file.path(source_folder, "pubmed_expected.json"),
    simplifyVector = FALSE
  )
  reports <- list_flatten(list_flatten(unname(map(groups, unname))))
  tibble(
    pmid = map_chr(reports, \(report) as.character(report$pmid)),
    label = map_chr(reports, \(report) as.character(report$hedges_is_rct))
  )
}

read_creat <- function(source_folder, part) {
  sheet <- readxl::read_excel(
    file.path(source_folder, paste0("CREAT_", part, ".xlsx")),
    sheet = "Sheet1", col_types = "text", .name_repair = "minimal"
  )
  tibble(pmid = sheet[[1]], label = sheet[[CREAT_LABEL_COLUMN]]) %>%
    filter(label %in% c("0", "1"))
}

read_seven_journals <- function(source_folder, records) {
  labels_by_doi <- c("train", "test") %>%
    map(\(part) {
      read_table(file.path(source_folder, paste0("rct_oncology_", part, ".csv")))
    }) %>%
    bind_rows() %>%
    transmute(
      doi_key = str_to_lower(str_trim(doi)),
      label = if_else(str_detect(accept, fixed("RCT")), "1", "0")
    )
  records %>%
    transmute(pmid, doi_key = str_to_lower(str_trim(doi))) %>%
    inner_join(labels_by_doi, by = "doi_key", relationship = "many-to-many") %>%
    select(pmid, label)
}
