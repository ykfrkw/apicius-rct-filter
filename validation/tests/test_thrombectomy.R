#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Test the reader of the thrombectomy dataset and the paired comparison with made-up
#          records.
# Inputs:  Temporary files.
# Outputs: Test results.
# Depends: testthat, scripts/00_prepare.R, utils/{thrombectomy,paired}.R. The zip command.

#4. source() and library() -----
library(testthat)
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "thrombectomy.R"))
source(here::here("utils", "paired.R"))

#5. Constants -----
WORKBOOK <- charToRaw("made-up workbook")
KNOWN_SHA256 <- hash_bytes(WORKBOOK)

#6. Function definitions -----
# A zip file holding one member, in a new temporary folder.
zip_one_file <- function(member, content) {
  folder <- tempfile()
  dir.create(file.path(folder, dirname(member)), recursive = TRUE, showWarnings = FALSE)
  writeBin(content, file.path(folder, member))
  archive <- file.path(folder, "download.zip")
  previous <- setwd(folder)
  on.exit(setwd(previous))
  utils::zip(zipfile = archive, files = member, flags = "-q")
  archive
}

#7. Executed statements -----
test_that("the workbook is read from a zip file or on its own", {
  alone <- tempfile(fileext = ".xlsx")
  writeBin(WORKBOOK, alone)
  expect_identical(read_workbook_bytes(alone, KNOWN_SHA256), WORKBOOK)
  archive <- zip_one_file("data/Final_evaluation.xlsx", WORKBOOK)
  # The made-up zip is not the study's zip, which is reported.
  expect_message(found <- read_workbook_bytes(archive, KNOWN_SHA256), "SHA-256")
  expect_identical(found, WORKBOOK)
})

test_that("another version is refused", {
  archive <- zip_one_file("Final_evaluation.xlsx", charToRaw("changed"))
  expect_error(suppressMessages(read_workbook_bytes(archive, KNOWN_SHA256)), "version")
})

test_that("labels follow label_changes.csv, not the wording of titles", {
  records <- tibble(distributor_row = as.character(2:5), pmid = c("1", "2", "3", "37740419"))
  given <- tibble(
    distributor_row = as.character(2:5),
    title = c("A trial: study protocol", "A trial", "A review protocol", "A trial"),
    is_labeled_rct = c(TRUE, TRUE, FALSE, TRUE),
    is_kept_by_classifier = c(TRUE, FALSE, TRUE, TRUE)
  )
  changes <- tibble(
    pmid = c("2", "3", "37740419"), label_before = c("RCT", "non-RCT", "RCT"),
    label_after = c("non-RCT", "RCT", "non-RCT"),
    when = c("first review", "first review", "review of missed records")
  )
  rows <- label_records(records, given, changes)
  # The first title names a protocol but is not listed, so its label stays.
  expect_identical(rows$corrected_rct, c("1", "0", "1", "0"))
  expect_identical(rows$before_missed_review_rct, c("1", "0", "1", "1"))
  expect_identical(rows$distributed_rct, c("1", "1", "0", "1"))
  expect_identical(rows$has_protocol_title, c(TRUE, FALSE, TRUE, FALSE))
  expect_identical(rows$classifier, c("1", "0", "1", "1"))
  wrong_start <- changes %>% mutate(label_before = "non-RCT")
  expect_error(label_records(records, given, wrong_start), "does not start")
})

test_that("the paired interval is symmetric and has width without discordant pairs", {
  interval <- tango_interval(9, 3, 44)
  expect_equal(tango_interval(3, 9, 44), -rev(interval), tolerance = 1e-6)
  z_squared <- 1.959963984540054^2
  bound <- z_squared / (149 + z_squared)
  expect_equal(tango_interval(0, 0, 149), c(-bound, bound), tolerance = 1e-6)
})

test_that("the verdict needs enough trials", {
  judge <- function(interval, best_lower_limit) {
    judge_noninferiority(interval, best_lower_limit, is_more_specific = TRUE)
  }
  expect_identical(judge(c(-0.01, 0.05), -0.03), "inconclusive")
  expect_identical(judge(c(-0.01, 0.05), -0.01), "at least as good")
  expect_identical(judge(c(-0.03, 0.05), -0.01), "criterion not met")
})
