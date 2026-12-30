#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Build the sensitivity analyses of the five datasets (Table S4), in one long table.
#          A cell is empty where the analysis does not report that number.
# Inputs:  Rows of reference_local.csv, read with read_reference().
# Outputs: Functions and constants only.
# Depends: utils/{tables,accuracy}.R.

#4. Constants -----
SENSITIVITY_COLUMNS <- c("datasets", "analysis", "method", "cutoff", ACCURACY_COLUMNS)
BALANCED <- keeps_by_filter("balanced")
HIGH <- keeps_by_filter("high_sensitivity")
JEV_RECOMMENDED <- keeps_by_score("1.16", RECOMMENDED_CUTOFF)
RECOMMENDED_TEXT <- format_cutoff(RECOMMENDED_CUTOFF)
CAUTIOUS_TEXT <- format_cutoff(CAUTIOUS_CUTOFF)
WITHOUT_HEDGES <- list(
  "All except Clinical Hedges" = setdiff(DATASET_GROUPS[["Five"]], "Clinical Hedges"),
  "Unconditioned, except Clinical Hedges" =
    setdiff(DATASET_GROUPS[[UNCONDITIONED_GROUP]], "Clinical Hedges")
)
CREAT_POOLED <- list("Two CREAT" = c("CREAT random", "CREAT cancer"))
# Reference labels and averaging: name = list(estimator, label column).
REFERENCES <- list(
  "Human-confirmed, pooled" = list(pooled_rates, "corrected_rct"),
  "Human-confirmed, equal-dataset" = list(mean_rates, "corrected_rct"),
  "Human-confirmed, weighted" = list(weighted_rates, "corrected_rct"),
  "Original, pooled" = list(pooled_rates, "original_rct"),
  "Original, equal-dataset" = list(mean_rates, "original_rct")
)

#5. Function definitions -----
# A method is a list(name, cutoff, keeps); `...` adds numbers to its row.
new_method <- function(name, cutoff, keeps) list(name = name, cutoff = cutoff, keeps = keeps)

new_row <- function(datasets, analysis, method, ...) {
  name <- method$name
  cutoff <- method$cutoff
  tibble(datasets = datasets, analysis = analysis, method = name, cutoff = cutoff, ...)
}

rate_cells <- function(rates) {
  list(
    sensitivity_percent = format_percent(rates[["sensitivity"]]),
    specificity_percent = format_percent(rates[["specificity"]])
  )
}

# Score at or above 0.12, or no abstract: the optional, more cautious setting.
keeps_without_abstract <- function(records) {
  records$has_abstract == "0" | JEV_RECOMMENDED(records)
}

comparator_methods <- function(group, balanced_name, high_name) {
  methods <- list(new_method(balanced_name, "", BALANCED))
  if (group == UNCONDITIONED_GROUP) {
    methods <- c(methods, list(new_method(high_name, "", HIGH)))
  }
  methods
}

matched_method <- function(records, cohorts, name, comparator, estimate) {
  cutoff <- find_matched_cutoff(records, cohorts, comparator, estimate)
  new_method(name, format_cutoff(cutoff), keeps_by_score("1.16", cutoff))
}

five_dataset_methods <- function(records, group, estimate) {
  cohorts <- DATASET_GROUPS[[group]]
  methods <- c(
    comparator_methods(group, "Cochrane balanced", "Cochrane high-sensitivity filter"),
    list(
      new_method(
        "Jev, title alone if no abstract (recommended)", RECOMMENDED_TEXT, JEV_RECOMMENDED
      ),
      new_method(
        "Jev, always retained if no abstract (optional)", RECOMMENDED_TEXT, keeps_without_abstract
      ),
      matched_method(records, cohorts, "Jev (matched to balanced)", BALANCED, estimate)
    )
  )
  if (group == UNCONDITIONED_GROUP) {
    name <- "Jev (matched to high-sensitivity filter)"
    methods <- c(methods, list(matched_method(records, cohorts, name, HIGH, estimate)))
  }
  methods
}

# Every record counts once: the rows of five_datasets.csv.
analyze_five_datasets <- function(records) {
  imap(DATASET_GROUPS, function(cohorts, group) {
    map(five_dataset_methods(records, group, pooled_rates), function(setting) {
      tibble(datasets = group, method = setting$name, cutoff = setting$cutoff) %>%
        bind_cols(describe_accuracy(records, cohorts, setting$keeps))
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

analyze_references <- function(records) {
  imap(DATASET_GROUPS, function(cohorts, group) {
    methods <- list(
      new_method("Jev 0.12", RECOMMENDED_TEXT, JEV_RECOMMENDED),
      new_method("Jev 0.02", CAUTIOUS_TEXT, keeps_by_score("1.16", CAUTIOUS_CUTOFF)),
      new_method("Balanced filter", "", BALANCED)
    )
    if (group == UNCONDITIONED_GROUP) {
      methods <- c(methods, list(new_method("High-sensitivity filter", "", HIGH)))
    }
    imap(REFERENCES, function(reference, reference_name) {
      estimate <- reference[[1]]
      # weighted_rates() always uses the corrected labels.
      options <- if (reference[[2]] == "original_rct") list(label = "original_rct") else list()
      map(methods, function(method) {
        rates <- do.call(estimate, c(list(records, cohorts, method$keeps), options))
        analysis <- paste("Reference labels and averaging:", reference_name)
        new_row(group, analysis, method, !!!rate_cells(rates))
      }) %>%
        bind_rows()
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

analyze_missing_abstracts <- function(records) {
  with_abstract <- records %>% filter(has_abstract == "1")
  imap(DATASET_GROUPS, function(cohorts, group) {
    filters <- comparator_methods(group, "Balanced filter", "High-sensitivity filter")
    scored <- new_method("Jev 0.12", RECOMMENDED_TEXT, JEV_RECOMMENDED)
    whole <- c(filters, list(
      new_method(
        "Jev 0.12, title alone if no abstract (recommended)", RECOMMENDED_TEXT, JEV_RECOMMENDED
      ),
      new_method(
        "Jev 0.12, always retained if no abstract (optional)", RECOMMENDED_TEXT,
        keeps_without_abstract
      )
    ))
    restricted <- map(c(filters, list(scored)), function(method) {
      method$name <- paste0(method$name, ", records with an abstract")
      method
    })
    describe <- function(method, part) {
      counts <- count_records(part, cohorts, method$keeps)
      rates <- pooled_rates(part, cohorts, method$keeps)
      new_row(
        group, "Records without an abstract", method, !!!rate_cells(rates),
        records = as.character(sum(part$cohort %in% cohorts)),
        retained = as.character(counts[["retained"]]),
        rct_reports_missed = as.character(counts[["missed"]])
      )
    }
    bind_rows(map(whole, describe, part = records), map(restricted, describe, part = with_abstract))
  }) %>%
    bind_rows()
}

analyze_weighted <- function(records) {
  imap(DATASET_GROUPS, function(cohorts, group) {
    methods <- five_dataset_methods(records, group, weighted_rates)
    first_matched <- which(map_lgl(methods, \(method) str_detect(method$name, "matched")))[[1]]
    cautious_rule <- new_method(
      "Jev (development rule)", CAUTIOUS_TEXT, keeps_by_score("1.16", CAUTIOUS_CUTOFF)
    )
    methods <- append(methods, list(cautious_rule), after = first_matched - 1)
    map(methods, function(method) {
      counts <- count_records(records, cohorts, method$keeps)
      rates <- weighted_rates(records, cohorts, method$keeps)
      new_row(
        group, "Weighted by sampling weights", method, !!!rate_cells(rates),
        retained = as.character(counts[["retained"]])
      )
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

use_first_review_labels <- function(records) {
  records %>% mutate(corrected_rct = first_review_rct)
}

# five_datasets.csv without the second look at the 18 proposals the clinician had first declined.
analyze_first_review <- function(records) {
  analyze_five_datasets(use_first_review_labels(records)) %>%
    mutate(analysis = "First review only")
}

# five_datasets.csv and the weighted analysis without the review of missed records.
analyze_without_missed_review <- function(records) {
  labeled <- use_labels_before_missed_review(records)
  unweighted <- analyze_five_datasets(labeled) %>%
    mutate(analysis = "Without the review of missed records")
  weighted <- analyze_weighted(labeled) %>%
    mutate(analysis = "Weighted, without the review of missed records")
  bind_rows(unweighted, weighted)
}

full_rows <- function(records, datasets, cohorts, analysis, method) {
  new_row(datasets, analysis, method) %>%
    bind_cols(describe_accuracy(records, cohorts, method$keeps))
}

analyze_cautious_cutoff <- function(records) {
  method <- new_method("Jev", CAUTIOUS_TEXT, keeps_by_score("1.16", CAUTIOUS_CUTOFF))
  imap(DATASET_GROUPS, function(cohorts, group) {
    bind_rows(
      full_rows(records, group, cohorts, "Development-rule cutoff, final labels", method),
      full_rows(
        use_first_review_labels(records), group, cohorts,
        "Development-rule cutoff, first review only", method
      ),
      full_rows(
        use_labels_before_missed_review(records), group, cohorts,
        "Development-rule cutoff, without the review of missed records", method
      )
    )
  }) %>%
    bind_rows()
}

analyze_without_hedges <- function(records) {
  imap(WITHOUT_HEDGES, function(cohorts, group) {
    methods <- list(new_method("Cochrane balanced", "", BALANCED))
    if (group != "All except Clinical Hedges") {
      methods <- c(methods, list(new_method("Cochrane high-sensitivity filter", "", HIGH)))
    }
    methods <- c(methods, list(new_method("Jev 0.12", RECOMMENDED_TEXT, JEV_RECOMMENDED)))
    map(methods, \(method) {
      full_rows(records, group, cohorts, "Without Clinical Hedges", method)
    }) %>%
      bind_rows()
  }) %>%
    bind_rows()
}

# The high-sensitivity filter followed by Jev, and the two CREAT datasets pooled.
analyze_filter_then_jev <- function(records) {
  labelings <- list(
    "corrected labels" = records,
    "labels before the review of missed records" = use_labels_before_missed_review(records),
    "original labels" = records %>% mutate(corrected_rct = original_rct)
  )
  filter_then_jev <- new_method(
    "High-sensitivity filter followed by Jev 0.12", RECOMMENDED_TEXT,
    \(rows) HIGH(rows) & JEV_RECOMMENDED(rows)
  )
  creat_methods <- list(
    new_method("Cochrane balanced", "", BALANCED),
    new_method("Jev 0.12", RECOMMENDED_TEXT, JEV_RECOMMENDED)
  )
  imap(labelings, function(labeled, labels) {
    followed <- full_rows(
      labeled, UNCONDITIONED_GROUP, DATASET_GROUPS[[UNCONDITIONED_GROUP]],
      paste("Filter followed by Jev,", labels), filter_then_jev
    )
    creat <- imap(CREAT_POOLED, function(cohorts, group) {
      analysis <- paste("CREAT datasets pooled,", labels)
      map(creat_methods, \(method) full_rows(labeled, group, cohorts, analysis, method)) %>%
        bind_rows()
    })
    bind_rows(followed, bind_rows(creat))
  }) %>%
    bind_rows()
}

build_sensitivity_analyses <- function(records) {
  analyses <- list(
    analyze_references, analyze_missing_abstracts, analyze_weighted, analyze_first_review,
    analyze_without_missed_review, analyze_cautious_cutoff, analyze_without_hedges,
    analyze_filter_then_jev
  )
  map(analyses, \(analyze) analyze(records)) %>%
    bind_rows() %>%
    select(all_of(SENSITIVITY_COLUMNS))
}
