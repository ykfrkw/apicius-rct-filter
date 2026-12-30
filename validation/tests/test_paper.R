#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Check results/ against counts made independently of these scripts, and the post hoc and
#          planned differences of supplement S5. The tables of the revised paper are not checked
#          here yet.
# Inputs:  results/*.csv; tests/paper/independent_counts.csv.
# Outputs: Test results.
# Depends: testthat, scripts/00_prepare.R. No source data is needed.

#4. source() and library() -----
library(testthat)
source(here::here("scripts", "00_prepare.R"))

#5. Constants -----
COMPARED_COLUMNS <- c(
  "rct_reports", "rct_reports_missed", "sensitivity_percent", "specificity_percent", "retained"
)

#6. Function definitions -----
read_result <- function(name) read_table(here::here("results", paste0(name, ".csv")))

# by_dataset.csv names the dataset in `dataset`; six_datasets.csv has no `labels` column.
find_result_row <- function(expected) {
  results <- read_result(expected$file)
  if ("dataset" %in% names(results)) {
    results <- results %>% rename(datasets = dataset)
  }
  if (expected$labels != "") {
    results <- results %>% filter(labels == expected$labels)
  }
  results %>% filter(datasets == expected$datasets, method == expected$method)
}

#7. Executed statements -----
test_that("independent counts", {
  expected <- read_table(here::here("tests", "paper", "independent_counts.csv"))
  for (row in seq_len(nrow(expected))) {
    wanted <- expected[row, ]
    found <- find_result_row(wanted)
    expect_identical(nrow(found), 1L, info = paste(wanted$datasets, wanted$method))
    # An empty cell is a number that was not counted independently.
    counted_columns <- keep(COMPARED_COLUMNS, \(column) wanted[[column]] != "")
    expect_identical(
      unname(unlist(found[counted_columns])), unname(unlist(wanted[counted_columns])),
      info = paste(wanted$datasets, wanted$labels, wanted$method)
    )
  }
})

test_that("Supplement S5, differences from the Cochrane filters and the classifier", {
  differences <- function(name) {
    read_result(name) %>%
      filter(method != "Jev 0.12") %>%
      mutate(cell = paste(difference_points, difference_ci_low, difference_ci_high, verdict))
  }
  expect_identical(
    str_trim(differences("thrombectomy_planned")$cell),
    c(
      "-15.65 -22.97 -9.23 criterion not met", "-17.01 -24.09 -11.24 criterion not met",
      "-16.33 -23.53 -10.21"
    )
  )
  post_hoc <- differences("thrombectomy_without_protocols") %>%
    filter(method != "Cochrane RCT Classifier")
  expect_identical(
    post_hoc$cell[c(1, 3, 5, 6)],
    c(
      "1.65 -2.34 6.33 criterion not met", "2.50 -0.68 7.09 at least as good",
      "0.85 -2.33 4.64 inconclusive", "0.00 -3.15 3.15 inconclusive"
    )
  )
})
