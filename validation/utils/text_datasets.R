#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Recalculate Tables S1 and S2 of the supplement, as far as the data here allow.
# Inputs:  Records of the six datasets; data/audit_weights.csv; the CREAT source files.
# Outputs: Functions and constants only.
# Depends: utils/{tables,accuracy,sources,six_datasets}.R.
#          Not recalculated: the exclusions of Table S1, the judgments of the six AI models, the
#          records they flagged and which thrombectomy records were reviewed.

#4. Constants -----
STRATUM_JEV_VERSIONS <- c("Five" = "1.14", "Thrombectomy" = "1.16")

#5. Function definitions -----
# One row for each row of Table S1 (records and original labels).
count_datasets <- function(records) {
  original <- use_original_labels(records)
  map(SIX_GROUPS$Six, function(dataset_name) {
    in_dataset <- original %>% filter(cohort == dataset_name)
    tibble(
      dataset = dataset_name, records = as.character(nrow(in_dataset)),
      rct = as.character(sum(in_dataset$corrected_rct == "1")),
      non_rct = as.character(sum(in_dataset$corrected_rct == "0"))
    )
  }) %>%
    bind_rows()
}

# The sampling stratum of each record, with the labels and classifier decisions before review.
assign_strata <- function(records, version) {
  is_kept_by_jev <- keeps_by_score(version, RECOMMENDED_CUTOFF)(records)
  is_kept_by_filter <- METHODS$balanced$keeps(records)
  records %>%
    mutate(
      stratum = case_when(
        corrected_rct == "1" & is_kept_by_jev & is_kept_by_filter ~ "RCT, retained by both",
        corrected_rct == "1" ~ "RCT, removed by one or both",
        is_kept_by_jev & is_kept_by_filter ~ "Non-RCT-labeled, retained by both",
        is_kept_by_jev ~ "Non-RCT-labeled, retained by Jev only",
        is_kept_by_filter ~ "Non-RCT-labeled, retained by the balanced filter only",
        .default = "Non-RCT-labeled, removed by both"
      )
    )
}

# Records per stratum of Table S2 and, where the sample is known, records reviewed.
count_strata <- function(records) {
  original <- use_original_labels(records)
  sampled <- read_data("audit_weights.csv") %>%
    select(cohort, pmid) %>%
    mutate(is_sampled = TRUE)
  imap(STRATUM_JEV_VERSIONS, function(version, part) {
    cohorts <- if (part == "Five") FIVE_DATASETS else THROMBECTOMY
    in_part <- original %>% filter(cohort %in% cohorts)
    assign_strata(in_part, version) %>%
      left_join(sampled, by = c("cohort", "pmid")) %>%
      group_by(stratum) %>%
      summarise(records = n(), reviewed = sum(is_sampled %in% TRUE), .groups = "drop") %>%
      mutate(datasets = part)
  }) %>%
    bind_rows()
}

# The paper splits the RCT-labeled records of the five datasets by the AI flag, which is not
# here, so they are compared as one sum.
pool_rct_strata <- function(strata) {
  strata %>%
    mutate(stratum = if_else(
      datasets == "Five" & str_detect(stratum, "RCT-labeled, flagged|^Other RCT|^RCT, "),
      "RCT-labeled", stratum
    )) %>%
    group_by(datasets, stratum) %>%
    summarise(across(c(records, reviewed), \(count) sum(as.integer(count))), .groups = "drop")
}

# Rows of Table S2 as the paper names them, computed from the data.
build_strata_comparison <- function(records, printed) {
  printed_rows <- printed %>%
    filter(stratum != "Total") %>%
    mutate(stratum = str_replace(stratum, "^RCT-labeled, (retained|removed)", "RCT, \\1")) %>%
    pool_rct_strata()
  computed <- pool_rct_strata(count_strata(records))
  joined <- full_join(printed_rows, computed,
    by = c("datasets", "stratum"), suffix = c("_paper", "_computed")
  )
  # The thrombectomy sample is not in this repository.
  is_sample_known <- joined$datasets == "Five"
  totals <- printed %>%
    filter(stratum == "Total") %>%
    mutate(
      computed = map_chr(datasets, function(part) {
        as.character(sum(computed$records[computed$datasets == part]))
      })
    )
  bind_rows(
    joined %>%
      transmute(
        name = paste("Table S2,", datasets, stratum, "records"),
        computed = as.character(records_computed), paper = as.character(records_paper)
      ),
    joined %>%
      filter(is_sample_known) %>%
      transmute(
        name = paste("Table S2,", datasets, stratum, "reviewed"),
        computed = as.character(reviewed_computed), paper = as.character(reviewed_paper)
      ),
    totals %>% transmute(
      name = paste("Table S2,", datasets, "total records"), computed,
      paper = records
    )
  )
}

# Cells of Table S1 as one row per number.
build_dataset_comparison <- function(records, printed) {
  to_long <- function(table) {
    table %>%
      select(dataset, records, rct, non_rct) %>%
      pivot_longer(!dataset, names_to = "column", values_to = "value") %>%
      transmute(name = paste("Table S1,", dataset, column), value)
  }
  full_join(to_long(count_datasets(records)), to_long(printed),
    by = "name", suffix = c("_computed", "_paper")
  ) %>%
    transmute(name, computed = value_computed, paper = value_paper)
}

# RCT labels in the two CREAT files, before any record is left out.
check_creat_files <- function(source_folder) {
  counts <- map_int(c("random", "cancer"), function(part) {
    sum(read_creat(source_folder, part)$label == "1")
  })
  tibble(
    name = paste("RCT labels in the CREAT file,", c("random", "cancer")),
    computed = as.character(counts)
  )
}
