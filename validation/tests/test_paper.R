#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Check that results/ holds the numbers of Tables 1, 2, S3 and S4 of the paper, counts
#          made independently of these scripts, and the differences of supplement S5.
# Inputs:  results/*.csv; tests/paper/*.csv. The tables there were copied from the paper.
# Outputs: Test results.
# Depends: testthat, scripts/00_prepare.R. No source data is needed.

#4. source() and library() -----
library(testthat)
source(here::here("scripts", "00_prepare.R"))

#5. Constants -----
S4_COLUMNS <- c("jev_0_12", "jev_0_02", "balanced", "high_sensitivity")
NOT_ESTIMABLE <- "NE"
NOT_CALCULATED <- "\u2014"
# Labels in pooled_sensitivity_analyses.csv and the Jev method of each analysis of Table S4.
POOLED_ANALYSES <- list(
  "Main analysis" = c(labels = "corrected", jev = "Jev 0.12"),
  "Original labels" = c(labels = "original", jev = "Jev 0.12"),
  "Without the review of missed records" =
    c(labels = "without the review of missed records", jev = "Jev 0.12"),
  "No abstract: always retained" =
    c(labels = "corrected", jev = "Jev 0.12, no abstract: always retained"),
  "High-sensitivity filter, then Jev" =
    c(labels = "corrected", jev = "High-sensitivity filter, then Jev 0.12")
)
# Analysis and methods in sensitivity_analyses.csv for the datasets without thrombectomy.
FILTERS <- c(balanced = "Cochrane balanced", high_sensitivity = "Cochrane high-sensitivity filter")
FIVE_ANALYSES <- list(
  "Corrected labels" = list(
    analysis = "Reference labels and averaging: Human-confirmed, pooled",
    methods = c(
      jev_0_12 = "Jev 0.12", jev_0_02 = "Jev 0.02",
      balanced = "Balanced filter", high_sensitivity = "High-sensitivity filter"
    )
  ),
  "Without the second look" = list(
    analysis = "First review only",
    methods = c(jev_0_12 = "Jev, title alone if no abstract (recommended)", FILTERS)
  ),
  "Weighted" = list(
    analysis = "Weighted by sampling weights",
    methods = c(
      jev_0_12 = "Jev, title alone if no abstract (recommended)",
      jev_0_02 = "Jev (development rule)", FILTERS
    )
  ),
  "Weighted; no abstract: always retained" = list(
    analysis = "Weighted by sampling weights",
    methods = c(jev_0_12 = "Jev, always retained if no abstract (optional)", FILTERS)
  )
)
COUNTED_COLUMNS <- c(
  "rct_reports", "rct_reports_missed", "sensitivity_percent", "specificity_percent", "retained"
)

#6. Function definitions -----
read_expected <- function(name) read_table(here::here("tests", "paper", name))
read_result <- function(name) read_table(here::here("results", paste0(name, ".csv")))

join_rates <- function(rows) {
  paste0(rows$sensitivity_percent, "/", rows$specificity_percent)
}

# The "sensitivity/specificity" cell of Table S4 as results/ holds it; NE where there is no row.
find_s4_cell <- function(group, analysis_name, column) {
  if (analysis_name %in% names(POOLED_ANALYSES)) {
    pooled <- POOLED_ANALYSES[[analysis_name]]
    method_name <- switch(column,
      jev_0_12 = pooled[["jev"]],
      jev_0_02 = "Jev 0.02",
      FILTERS[[column]]
    )
    found <- read_result("pooled_sensitivity_analyses") %>%
      filter(datasets == group, labels == pooled[["labels"]], method == method_name)
  } else {
    mapping <- FIVE_ANALYSES[[analysis_name]]
    found <- read_result("sensitivity_analyses") %>% filter(datasets == group)
    if (analysis_name == "Without the second look" && column == "jev_0_02") {
      found <- found %>% filter(analysis == "Development-rule cutoff, first review only")
    } else {
      found <- found %>%
        filter(analysis == mapping$analysis, method %in% mapping$methods[column])
    }
  }
  if (nrow(found) == 0) {
    return(NOT_ESTIMABLE)
  }
  join_rates(found)
}

# by_dataset.csv names the dataset in `dataset`; six_datasets.csv has no `labels` column.
find_counted_row <- function(expected) {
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
test_that("Tables 1 and 2", {
  expected <- read_expected("tables_1_2.csv")
  for (name in unique(expected$file)) {
    wanted <- expected %>%
      filter(file == name) %>%
      select(!file)
    found <- read_result(name) %>%
      mutate(
        retained_percent = sprintf("%.1f", 100 * as.numeric(retained) / as.numeric(records))
      ) %>%
      select(all_of(names(wanted)))
    expect_identical(as.data.frame(found), as.data.frame(wanted), info = name)
  }
})

test_that("Table S3", {
  expected <- read_expected("table_s3.csv")
  found <- read_result("by_dataset") %>% filter(labels %in% c("corrected", "original"))
  expect_identical(nrow(found), 2L * nrow(expected))
  columns <- c(
    "sensitivity_percent", "sensitivity_percent_ci_low", "sensitivity_percent_ci_high",
    "specificity_percent", "rct_reports_missed", "rct_reports", "retained", "records"
  )
  for (row in seq_len(nrow(expected))) {
    wanted <- expected[row, ]
    for (labeling in c("corrected", "original")) {
      suffix <- str_sub(labeling, end = 1)
      cells <- found %>%
        filter(dataset == wanted$dataset, method == wanted$method, labels == labeling)
      printed <- c(
        wanted[[paste0("sens_", suffix)]], wanted[[paste0("sens_", suffix, "_low")]],
        wanted[[paste0("sens_", suffix, "_high")]], wanted[[paste0("spec_", suffix)]],
        wanted[[paste0("missed_", suffix)]], wanted[[paste0("rct_", labeling)]],
        wanted$retained, wanted$records
      )
      expect_identical(
        unname(unlist(cells[columns])), unname(unlist(printed)),
        info = paste(wanted$dataset, wanted$method, labeling)
      )
    }
  }
})

test_that("Table S4", {
  expected <- read_expected("table_s4.csv")
  for (row in seq_len(nrow(expected))) {
    wanted <- expected[row, ]
    for (column in S4_COLUMNS) {
      if (wanted[[column]] == NOT_CALCULATED) {
        next
      }
      # These rows of the paper repeat the filters of the row without the Jev setting.
      analysis_name <- wanted$analysis
      if (column %in% names(FILTERS)) {
        analysis_name <- switch(analysis_name,
          "No abstract: always retained" = ,
          "High-sensitivity filter, then Jev" = "Main analysis",
          "Weighted; no abstract: always retained" = "Weighted",
          analysis_name
        )
      }
      expect_identical(
        find_s4_cell(wanted$datasets, analysis_name, column), wanted[[column]],
        info = paste(wanted$datasets, wanted$analysis, column)
      )
    }
  }
})

test_that("independent counts", {
  expected <- read_expected("independent_counts.csv")
  for (row in seq_len(nrow(expected))) {
    wanted <- expected[row, ]
    found <- find_counted_row(wanted)
    expect_identical(nrow(found), 1L, info = paste(wanted$datasets, wanted$method))
    # An empty cell is a number that was not counted independently.
    counted_columns <- keep(COUNTED_COLUMNS, \(column) wanted[[column]] != "")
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
