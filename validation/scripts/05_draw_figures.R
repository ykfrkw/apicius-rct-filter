#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Draw Figures 1 and 2 of the paper.
# Inputs:  reference_local.csv; your thrombectomy download as the first argument; data/*.csv.
# Outputs: figures/{figure1,figure2}.png. The font is Arial where it is installed.
# Depends: scripts/00_prepare.R, utils/{thrombectomy,six_datasets,figures}.R.
# Usage:   Rscript scripts/05_draw_figures.R path/to/download.zip

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))
source(here::here("utils", "thrombectomy.R"))
source(here::here("utils", "six_datasets.R"))
source(here::here("utils", "figures.R"))

#5. Function definitions -----
draw_all_figures <- function(thrombectomy_path) {
  records <- read_six_datasets(here::here("reference_local.csv"), thrombectomy_path)
  walk(names(FIGURES), \(file_name) draw_figure(records, file_name))
  save_session_info()
}

#6. Executed statements -----
arguments <- commandArgs(trailingOnly = TRUE)
if (length(arguments) != 1) {
  stop("Usage: Rscript scripts/05_draw_figures.R path/to/download.zip")
}
draw_all_figures(arguments[[1]])
