#1. Copyright statement -----
# (c) 2026 Yuki Furukawa. Apache-2.0.

#2. Author -----
# Author: Yuki Furukawa
# Date: 2026-12-30

#3. File description -----
# Purpose: Fetch the current title and abstract of the benchmark records from PubMed, for your
#          own use. Not needed to reproduce any result. No model is called.
# Inputs:  data/scores.csv or a part of it; an email address, which NCBI asks for.
# Outputs: One JSON line per record.
# Depends: scripts/00_prepare.R, httr2, xml2, jsonlite.
# Usage:   Rscript scripts/07_retrieve_pubmed.R data/scores.csv YOUR_ADDRESS local_input.jsonl

#4. source() and library() -----
source(here::here("scripts", "00_prepare.R"))

#5. Constants -----
EFETCH_ADDRESS <- "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
RECORDS_PER_REQUEST <- 100
PAUSE_SECONDS <- 0.5
REQUEST_TIMEOUT_SECONDS <- 60

#6. Function definitions -----
read_text <- function(node, path) {
  found <- xml2::xml_find_first(node, path)
  if (is.na(found)) "" else xml2::xml_text(found)
}

read_abstract <- function(article) {
  parts <- xml2::xml_find_all(article, "Abstract/AbstractText")
  labels <- xml2::xml_attr(parts, "Label", default = "")
  texts <- xml2::xml_text(parts)
  paste(if_else(labels == "", texts, paste0(labels, ": ", texts)), collapse = "\n")
}

fetch_articles <- function(pmids, email) {
  response <- httr2::request(EFETCH_ADDRESS) %>%
    httr2::req_body_form(
      db = "pubmed", id = paste(pmids, collapse = ","), retmode = "xml",
      tool = "apicius-rct-filter", email = email
    ) %>%
    httr2::req_timeout(REQUEST_TIMEOUT_SECONDS) %>%
    httr2::req_perform()
  citations <- httr2::resp_body_xml(response) %>%
    xml2::xml_find_all("./PubmedArticle/MedlineCitation")
  map(citations, function(citation) {
    article <- xml2::xml_find_first(citation, "Article")
    tibble(
      pmid = read_text(citation, "PMID"), title = read_text(article, "ArticleTitle"),
      abstract = read_abstract(article)
    )
  }) %>%
    bind_rows()
}

describe_record <- function(pmid, articles) {
  article <- articles[articles$pmid == pmid, ]
  if (nrow(article) == 0) {
    return(list(pmid = pmid, status = "not retrieved"))
  }
  retrieved <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S+00:00", tz = "UTC")
  list(
    pmid = pmid, title = article$title[[1]], abstract = article$abstract[[1]],
    retrieved_utc = retrieved
  )
}

retrieve_pubmed <- function(records_path, email, output_path) {
  records <- read_table(records_path)
  batches <- split(records$pmid, ceiling(seq_along(records$pmid) / RECORDS_PER_REQUEST))
  output <- file(output_path, open = "w", encoding = "UTF-8")
  on.exit(close(output))
  for (pmids in batches) {
    articles <- fetch_articles(pmids, email)
    lines <- map_chr(pmids, function(pmid) {
      as.character(jsonlite::toJSON(describe_record(pmid, articles), auto_unbox = TRUE))
    })
    writeLines(enc2utf8(lines), output, useBytes = TRUE)
    Sys.sleep(PAUSE_SECONDS)
  }
}

#7. Executed statements -----
arguments <- commandArgs(trailingOnly = TRUE)
if (length(arguments) != 3) {
  stop("Usage: Rscript scripts/07_retrieve_pubmed.R records.csv YOUR_ADDRESS output.jsonl")
}
retrieve_pubmed(arguments[[1]], arguments[[2]], arguments[[3]])
