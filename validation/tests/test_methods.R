#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Test the combined methods with made-up records.
# Inputs:  None.
# Outputs: Test results.
# Depends: testthat, scripts/00_prepare.R, utils/{thrombectomy,six_datasets}.R.

#4. source() and library() -----
library(testthat)
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "thrombectomy.R"))
source(here::here("utils", "six_datasets.R"))

#5. Constants -----
# Every combination of the filter and a score on each side of 0.12, then one without an abstract.
RECORDS <- tibble(
  high_sensitivity = c("1", "1", "0", "0", "0"),
  jev_1_16_0_score = c("0.12", "0.11", "0.9", "0", "0"),
  has_abstract = c("1", "1", "1", "1", "0")
)

#6. Function definitions -----
find_setting <- function(cohorts, name_start) {
  settings <- corrected_only_settings(cohorts)
  keep(settings, \(setting) str_starts(setting$name, name_start))
}

#7. Executed statements -----
test_that("the filter followed by Jev retains only what both retain", {
  found <- find_setting(SIX_GROUPS$Four, "High-sensitivity filter, then")
  expect_length(found, 1)
  expect_identical(found[[1]]$keeps(RECORDS), c(TRUE, FALSE, FALSE, FALSE, FALSE))
})

test_that("it is not offered where the filter cannot be evaluated", {
  expect_length(find_setting(SIX_GROUPS$Six, "High-sensitivity filter, then"), 0)
})

test_that("records without an abstract can all be retained", {
  found <- find_setting(SIX_GROUPS$Six, "Jev 0.12, no abstract")
  expect_identical(found[[1]]$keeps(RECORDS), c(TRUE, FALSE, TRUE, FALSE, TRUE))
})
