#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate the numbers of the paper and supplement that are not cells of results/*.csv,
#          and compare each with the number as printed. tests/test_paper.R checks the tables that
#          are in results/.
# Inputs:  reference_local.csv; original_sources/CREAT_*.xlsx; your thrombectomy download as the
#          first argument; data/*.csv; tests/paper/{text_numbers,table_s1,table_s2}.csv.
# Outputs: One line per number on the console; stops if any differs or has no counterpart.
# Depends: scripts/00_prepare.R, utils/{thrombectomy,sources,six_datasets}.R,
#          utils/{text_numbers,text_main,text_datasets,text_thrombectomy}.R.
# Usage:   Rscript scripts/06_check_paper.R path/to/download.zip

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "thrombectomy.R"))
source(here::here("utils", "sources.R"))
source(here::here("utils", "six_datasets.R"))
source(here::here("utils", "text_numbers.R"))
source(here::here("utils", "text_main.R"))
source(here::here("utils", "text_datasets.R"))
source(here::here("utils", "text_thrombectomy.R"))

#5. Function definitions -----
read_printed <- function(name) read_table(here::here("tests", "paper", name))

compare_text_numbers <- function(records, thrombectomy_path) {
  computed <- bind_rows(
    check_main_text(records), check_label_changes(), check_missed_review(records),
    check_reassessed(records), check_missing_abstracts(records), check_medline(records),
    check_original_labels(records), check_versions(records), check_unblinded_changes(records),
    check_cutoffs(records), check_thrombectomy(records, thrombectomy_path),
    check_creat_files(here::here("original_sources"))
  )
  full_join(computed, read_printed("text_numbers.csv"), by = "name")
}

check_paper <- function(thrombectomy_path) {
  records <- read_six_datasets(here::here("reference_local.csv"), thrombectomy_path)
  report <- bind_rows(
    compare_text_numbers(records, thrombectomy_path),
    build_dataset_comparison(records, read_printed("table_s1.csv")),
    build_strata_comparison(records, read_printed("table_s2.csv"))
  ) %>%
    mutate(is_same = !is.na(computed) & !is.na(paper) & computed == paper)
  different <- report %>% filter(!is_same)
  message(sum(report$is_same), " of ", nrow(report), " numbers equal those of the paper.")
  if (nrow(different) > 0) {
    print(different, n = Inf, width = Inf)
    stop("Some numbers differ from the paper")
  }
}

#6. Executed statements -----
arguments <- commandArgs(trailingOnly = TRUE)
if (length(arguments) != 1) {
  stop("Usage: Rscript scripts/06_check_paper.R path/to/download.zip")
}
check_paper(arguments[[1]])
