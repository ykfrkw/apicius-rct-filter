"""Purpose: Fetch the current title and abstract of the benchmark records from PubMed, for your own use.
Inputs:  one CSV from ../data; an email address, which NCBI asks for.
Outputs: one JSON line per record, with a check against the text that was scored.
Depends: Python 3.12 standard library. No model is called.

Example: python retrieve_pubmed.py ../data/study_type_teller.csv --email you@example.org --out local_input.jsonl
"""
import argparse
import hashlib
import json
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from benchmark import read_csv

ADDRESS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
RECORDS_PER_REQUEST = 100
PAUSE_SECONDS = 0.5


def text_of(element):
    return "".join(element.itertext()) if element is not None else ""


def abstract_of(article):
    parts = []
    for part in article.findall("Abstract/AbstractText"):
        label = part.attrib.get("Label", "")
        parts.append(f"{label}: {text_of(part)}" if label else text_of(part))
    return "\n".join(parts)


def fetch(pmids, email):
    fields = {"db": "pubmed", "id": ",".join(pmids), "retmode": "xml", "tool": "apicius-rct-filter", "email": email}
    request = urllib.request.Request(ADDRESS, data=urllib.parse.urlencode(fields).encode())
    with urllib.request.urlopen(request, timeout=60) as response:
        root = ElementTree.fromstring(response.read())
    articles = {}
    for item in root.findall("./PubmedArticle"):
        citation = item.find("MedlineCitation")
        article = citation.find("Article")
        articles[text_of(citation.find("PMID"))] = (text_of(article.find("ArticleTitle")), abstract_of(article))
    return articles


def described(record, articles):
    if record["pmid"] not in articles:
        return {"pmid": record["pmid"], "status": "not retrieved"}
    title, abstract = articles[record["pmid"]]
    fingerprint = hashlib.sha256(f"{title}\n{abstract}".encode()).hexdigest()[:16]
    return {"pmid": record["pmid"], "title": title, "abstract": abstract, "same_text_as_scored": fingerprint == record["input_sha256_prefix16"],
            "retrieved_utc": datetime.now(UTC).isoformat()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--email", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int, help="fetch only the first records")
    arguments = parser.parse_args()
    records = read_csv(arguments.csv_file)[: arguments.limit]
    with arguments.out.open("w", encoding="utf-8") as target:
        for start in range(0, len(records), RECORDS_PER_REQUEST):
            batch = records[start : start + RECORDS_PER_REQUEST]
            articles = fetch([r["pmid"] for r in batch], arguments.email)
            target.writelines(json.dumps(described(r, articles), ensure_ascii=False) + "\n" for r in batch)
            time.sleep(PAUSE_SECONDS)


if __name__ == "__main__":
    main()
