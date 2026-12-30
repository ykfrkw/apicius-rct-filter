#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Load packages and shared functions for every validation script.
# Inputs:  utils/*.R.
# Outputs: Functions and constants in memory.
# Depends: R 4.5, tidyverse, here, digest. Run scripts from the validation directory.

#4. source() and library() -----
Sys.setenv(LANGUAGE = "en")
suppressPackageStartupMessages(library(tidyverse))
suppressMessages(here::i_am("scripts/00_prepare.R"))
source(here::here("utils", "tables.R"))
source(here::here("utils", "accuracy.R"))

#5. Function definitions -----
save_session_info <- function() {
  # Ignored by Git: it describes the computer that ran the analysis.
  writeLines(capture.output(sessionInfo()), here::here("session_info.txt"))
}
