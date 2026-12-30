#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Check the numbers given in the text of the paper and its supplement that are not cells
#          of results/*.csv. tests/test_paper.R checks Tables 1, 2, S3, S4 and the AUCs.
# Inputs:  reference_local.csv; your thrombectomy download as the first argument; data/*.csv.
# Outputs: One line per number on the console; stops if any differs.
# Depends: scripts/00_prepare.R, utils/{thrombectomy,six_datasets,text_numbers}.R.
# Usage:   Rscript scripts/06_check_paper.R path/to/download.zip

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "thrombectomy.R"))
source(here::here("utils", "six_datasets.R"))
source(here::here("utils", "text_numbers.R"))

#5. Function definitions -----
check_paper <- function(thrombectomy_path) {
  records <- read_six_datasets(here::here("reference_local.csv"), thrombectomy_path)
  checks <- bind_rows(
    check_label_changes(), check_reassessed(records), check_missing_abstracts(records),
    check_medline(records), check_original_labels(records), check_versions(records),
    check_unblinded_changes(records), check_cutoffs(records)
  )
  print(checks %>% mutate(result = if_else(paper == computed, "ok", "DIFFERENT")), n = Inf)
  if (any(checks$paper != checks$computed)) {
    stop("Some numbers differ from the paper")
  }
  message(nrow(checks), " numbers match the paper")
}

#6. Executed statements -----
arguments <- commandArgs(trailingOnly = TRUE)
if (length(arguments) != 1) {
  stop("Usage: Rscript scripts/06_check_paper.R path/to/download.zip")
}
check_paper(arguments[[1]])
