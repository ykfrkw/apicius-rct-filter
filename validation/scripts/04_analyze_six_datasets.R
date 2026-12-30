#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate Tables 1, 2, S3 and S4 (pooled datasets) and the AUCs.
# Inputs:  reference_local.csv, made by 01_rebuild_reference.R; your thrombectomy download
#          (zip file or Final_evaluation.xlsx) as the first argument;
#          data/{scores,thrombectomy_rows,label_changes}.csv.
# Outputs: results/{six_datasets,external_datasets,pooled_sensitivity_analyses,auc,by_dataset}.csv.
#          Pooled counts and rates only. No model is called.
# Depends: scripts/00_prepare.R, utils/{thrombectomy,six_datasets}.R, pROC.
# Usage:   Rscript scripts/04_analyze_six_datasets.R path/to/download.zip

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "thrombectomy.R"))
source(here::here("utils", "six_datasets.R"))

#5. Function definitions -----
analyze_six <- function(thrombectomy_path) {
  records <- read_six_datasets(here::here("reference_local.csv"), thrombectomy_path)
  write_result(build_accuracy_table(records, SIX_GROUPS), "six_datasets.csv")
  write_result(build_accuracy_table(records, EXTERNAL_GROUPS), "external_datasets.csv")
  write_result(build_area_table(records), "auc.csv")
  write_result(build_pooled_sensitivity_table(records), "pooled_sensitivity_analyses.csv")
  write_result(build_dataset_table(records), "by_dataset.csv")
  save_session_info()
}

#6. Executed statements -----
arguments <- commandArgs(trailingOnly = TRUE)
if (length(arguments) != 1) {
  stop("Usage: Rscript scripts/04_analyze_six_datasets.R path/to/download.zip")
}
analyze_six(arguments[[1]])
