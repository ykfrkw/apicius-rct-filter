#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Run every stage in order, each in a fresh R session.
# Inputs:  Your thrombectomy download as the first argument; the source files of the other five
#          datasets are downloaded if they are missing.
# Outputs: reference_local.csv, results/, figures/. Stops if a regenerated results/*.csv differs
#          from the one present before the run.
# Depends: scripts/01 to 06, tests/.
# Usage:   Rscript scripts/run_all.R path/to/download.zip

#4. Constants -----
RSCRIPT <- file.path(R.home("bin"), "Rscript")

#5. Function definitions -----
run_stage <- function(arguments) {
  message("== ", paste(arguments, collapse = " "))
  status <- system2(RSCRIPT, args = shQuote(arguments))
  if (status != 0) {
    stop("Stage failed: ", arguments[[1]])
  }
}

hash_results <- function() {
  paths <- list.files("results", pattern = "\\.csv$", full.names = TRUE)
  tools::md5sum(paths)
}

check_results_unchanged <- function(hashes_before) {
  hashes_after <- hash_results()
  is_same <- identical(hashes_before, hashes_after)
  if (!is_same) {
    paths <- union(names(hashes_before), names(hashes_after))
    differs <- !mapply(identical, hashes_before[paths], hashes_after[paths])
    stop(
      "Regenerated results differ from those present before the run: ",
      paste(paths[differs], collapse = ", ")
    )
  }
  message("The regenerated results/*.csv equal those present before the run.")
}

run_all <- function(thrombectomy_path) {
  hashes_before <- hash_results()
  run_stage(c("scripts/01_rebuild_reference.R", "--download"))
  run_stage("scripts/02_analyze_five_datasets.R")
  for (script in c(
    "03_analyze_thrombectomy", "04_analyze_six_datasets", "05_draw_figures",
    "06_check_paper"
  )) {
    run_stage(c(paste0("scripts/", script, ".R"), thrombectomy_path))
  }
  run_stage(c("-e", "testthat::test_dir('tests', stop_on_failure = TRUE)"))
  check_results_unchanged(hashes_before)
}

#6. Executed statements -----
arguments <- commandArgs(trailingOnly = TRUE)
if (length(arguments) != 1) {
  stop("Usage: Rscript scripts/run_all.R path/to/download.zip")
}
run_all(arguments[[1]])
