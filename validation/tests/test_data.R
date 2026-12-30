#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Check that the published validation data files agree with each other.
# Inputs:  data/.
# Outputs: Test results.
# Depends: testthat, jsonlite, scripts/00_prepare.R.

#4. source() and library() -----
library(testthat)
source(here::here("scripts", "00_prepare.R"))

#5. Constants -----
SCORE_HEADER <- c(
  "dataset", "pmid", "doi", "jev_1_16_0_score", "jev_1_14_0_score", "balanced",
  "high_sensitivity", "rct_tag", "medline", "has_abstract"
)

#6. Function definitions -----
key_records <- function(records) paste(records$dataset, records$pmid, sep = "|")

#7. Executed statements -----
test_that("scores hold every record once and no label or text", {
  scores <- read_scores()
  expect_identical(names(scores), SCORE_HEADER)
  expect_identical(nrow(scores), 16049L)
  expect_identical(anyDuplicated(key_records(scores)), 0L)
  expect_identical(sum(scores$has_abstract == "0"), 652L)
})

test_that("every thrombectomy record has a row number", {
  rows <- read_data("thrombectomy_rows.csv")
  expect_identical(names(rows), c("distributor_row", "pmid"))
  scored <- read_scores() %>% filter(dataset == "Thrombectomy")
  expect_identical(sort(rows$pmid), sort(scored$pmid))
})

test_that("label changes", {
  changes <- read_data("label_changes.csv")
  expect_true(all(key_records(changes) %in% key_records(read_scores())))
  expect_identical(nrow(changes), 196L)
  expect_identical(anyDuplicated(key_records(changes)), 0L)
  counts <- c(table(changes$when))
  expect_identical(
    counts[c("first review", "second look", "review of missed records")],
    c("first review" = 169L, "second look" = 16L, "review of missed records" = 11L)
  )
  expect_length(counts, 3)
  is_swapped <- map2_lgl(changes$label_before, changes$label_after, function(before, after) {
    setequal(c(before, after), c("RCT", "non-RCT"))
  })
  expect_true(all(is_swapped))
})

test_that("every abstract has a reuse license", {
  abstracts <- read_data("open_license_abstracts.csv")
  expect_identical(nrow(abstracts), 2405L)
  expect_true(all(key_records(abstracts) %in% key_records(read_scores())))
  required <- c("title", "abstract", "abstract_license", "abstract_license_evidence")
  expect_true(all(abstracts[required] != ""))
})

test_that("the manifest matches the files", {
  listed <- jsonlite::fromJSON(here::here("data", "manifest.json"))$files
  present <- setdiff(list.files(here::here("data")), "manifest.json")
  expect_setequal(names(listed), present)
  for (name in names(listed)) {
    hash <- digest::digest(file = here::here("data", name), algo = "sha256")
    expect_identical(hash, listed[[name]]$sha256, info = name)
  }
})
