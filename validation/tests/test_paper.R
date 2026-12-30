#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Check that results/ holds the numbers of Tables 1, 2, S3 and S4 and the AUCs of the
#          paper. The expected numbers were typed from the paper.
# Inputs:  results/*.csv; tests/paper/*.csv.
# Outputs: Test results.
# Depends: testthat, scripts/00_prepare.R. No source data is needed.

#4. source() and library() -----
library(testthat)
source(here::here("scripts", "00_prepare.R"))

#5. Constants -----
read_expected <- function(name) read_table(here::here("tests", "paper", name))
read_result <- function(name) read_table(here::here("results", paste0(name, ".csv")))
# Method named in the files of the datasets without thrombectomy, for each column of Table S4.
FIVE_METHODS <- list(
  "Corrected labels" = list(
    analysis = "Reference labels and averaging: Human-confirmed, pooled",
    jev_0_12 = "Jev 0.12", jev_0_02 = "Jev 0.02",
    balanced = "Balanced filter", high_sensitivity = "High-sensitivity filter"
  ),
  "Without the second look" = list(
    analysis = "First review only",
    jev_0_12 = "Jev, title alone if no abstract (recommended)",
    balanced = "Cochrane balanced", high_sensitivity = "Cochrane high-sensitivity filter"
  ),
  "Weighted" = list(
    analysis = "Weighted by sampling weights",
    jev_0_12 = "Jev, title alone if no abstract (recommended)",
    jev_0_02 = "Jev (development rule)",
    balanced = "Cochrane balanced", high_sensitivity = "Cochrane high-sensitivity filter"
  ),
  "Weighted; no abstract: always retained" = list(
    analysis = "Weighted by sampling weights",
    jev_0_12 = "Jev, always retained if no abstract (optional)",
    balanced = "Cochrane balanced", high_sensitivity = "Cochrane high-sensitivity filter"
  )
)
# Labels and Jev 0.12 method in pooled_sensitivity_analyses.csv, for each analysis of Table S4.
POOLED_LABELS <- c(
  "Main analysis" = "corrected", "Original labels" = "original",
  "Original labels in thrombectomy only" = "original in thrombectomy only",
  "No abstract: always retained" = "corrected",
  "High-sensitivity filter, then Jev" = "corrected"
)
POOLED_JEV <- c(
  "Main analysis" = "Jev 0.12", "Original labels" = "Jev 0.12",
  "Original labels in thrombectomy only" = "Jev 0.12",
  "No abstract: always retained" = "Jev 0.12, no abstract: always retained",
  "High-sensitivity filter, then Jev" = "High-sensitivity filter, then Jev 0.12"
)

#6. Function definitions -----
join_rates <- function(rows) {
  paste0(rows$sensitivity_percent, "/", rows$specificity_percent)
}

# The "sensitivity/specificity" cell of Table S4 as results/ holds it.
find_s4_cell <- function(group, analysis_name, column) {
  if (analysis_name %in% names(POOLED_LABELS)) {
    method_name <- switch(column,
      jev_0_12 = POOLED_JEV[[analysis_name]],
      jev_0_02 = "Jev 0.02",
      balanced = "Cochrane balanced",
      high_sensitivity = "Cochrane high-sensitivity filter"
    )
    # The filters' rows of the last two analyses are those of the main analysis.
    found <- read_result("pooled_sensitivity_analyses") %>%
      filter(datasets == group, labels == POOLED_LABELS[[analysis_name]], method == method_name)
    return(join_rates(found))
  }
  mapping <- FIVE_METHODS[[analysis_name]]
  if (analysis_name == "Without the second look" && column == "jev_0_02") {
    found <- read_result("sensitivity_analyses") %>%
      filter(datasets == group, analysis == "Development-rule cutoff, first review only")
    return(join_rates(found))
  }
  found <- read_result("sensitivity_analyses") %>%
    filter(datasets == group, analysis == mapping$analysis, method == mapping[[column]])
  join_rates(found)
}

#7. Executed statements -----
test_that("Tables 1 and 2", {
  expected <- read_expected("tables_1_2.csv")
  for (name in unique(expected$file)) {
    wanted <- expected %>%
      filter(file == name) %>%
      select(!file)
    found <- read_result(name) %>% select(all_of(names(wanted)))
    expect_equal(as.data.frame(found), as.data.frame(wanted), info = name)
  }
})

test_that("Table S3", {
  expected <- read_expected("table_s3.csv")
  found <- read_result("by_dataset")
  expect_equal(nrow(found), 2 * nrow(expected))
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
      typed <- c(
        wanted[[paste0("sens_", suffix)]], wanted[[paste0("sens_", suffix, "_low")]],
        wanted[[paste0("sens_", suffix, "_high")]], wanted[[paste0("spec_", suffix)]],
        wanted[[paste0("missed_", suffix)]], wanted[[paste0("rct_", labeling)]],
        wanted$retained, wanted$records
      )
      expect_equal(
        unname(unlist(cells[columns])), typed,
        info = paste(wanted$dataset, wanted$method, labeling)
      )
    }
  }
})

test_that("Table S4", {
  expected <- read_expected("table_s4.csv")
  for (row in seq_len(nrow(expected))) {
    wanted <- expected[row, ]
    for (column in c("jev_0_12", "jev_0_02", "balanced", "high_sensitivity")) {
      if (wanted[[column]] == "") {
        next
      }
      # "No abstract" and "filter, then Jev" repeat the filters of the main analysis.
      source_analysis <- wanted$analysis
      is_repeated <- column %in% c("balanced", "high_sensitivity") &&
        source_analysis %in% names(POOLED_LABELS)[4:5]
      if (is_repeated) {
        source_analysis <- "Main analysis"
      }
      is_weighted_repeat <- column %in% c("balanced", "high_sensitivity") &&
        source_analysis == "Weighted; no abstract: always retained"
      if (is_weighted_repeat) {
        source_analysis <- "Weighted"
      }
      expect_equal(
        find_s4_cell(wanted$datasets, source_analysis, column), wanted[[column]],
        info = paste(wanted$datasets, wanted$analysis, column)
      )
    }
  }
})

test_that("AUCs", {
  expected <- read_expected("auc.csv")
  found <- read_result("auc") %>% filter(labels == "corrected")
  for (row in seq_len(nrow(expected))) {
    wanted <- expected[row, ]
    cells <- found %>% filter(datasets == wanted$datasets)
    for (column in c("auc", "auc_ci_low", "auc_ci_high")) {
      expect_equal(
        sprintf("%.3f", as.numeric(cells[[column]])), wanted[[column]],
        info = paste(wanted$datasets, column)
      )
    }
  }
})

test_that("Supplement S4, versions of Jev", {
  found <- read_result("versions") %>% filter(cutoff == "0.12")
  expect_identical(found$rct_reports_missed, c("8", "11", "2", "6"))
  expect_identical(found$retained, c("2718", "2492", "2023", "1822"))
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
