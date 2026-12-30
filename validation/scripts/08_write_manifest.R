#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Write record counts and SHA-256 of the data files. Run only after a data file changes.
# Inputs:  data/.
# Outputs: data/manifest.json.
# Depends: scripts/00_prepare.R, digest, jsonlite.
# Usage:   Rscript scripts/08_write_manifest.R

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))

#5. Constants -----
MANIFEST_VERSION <- "0.1.0"

#6. Function definitions -----
describe_file <- function(name) {
  path <- here::here("data", name)
  entry <- list(sha256 = digest::digest(file = path, algo = "sha256"), bytes = file.size(path))
  if (str_ends(name, fixed(".csv"))) {
    entry$records <- nrow(read_table(path))
  }
  entry
}

write_manifest <- function() {
  names_listed <- setdiff(list.files(here::here("data")), "manifest.json") %>%
    sort(method = "radix")
  manifest <- list(
    version = MANIFEST_VERSION, files = set_names(map(names_listed, describe_file), names_listed)
  )
  text <- jsonlite::toJSON(manifest, auto_unbox = TRUE, pretty = 2)
  writeLines(text, here::here("data", "manifest.json"))
}

#7. Executed statements -----
write_manifest()
