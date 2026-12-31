"""Purpose: Read bounded PubMed and Crossref metadata using identifiers alone.
Inputs: A shared rate limiter, optional NCBI credential and injectable transport.
Outputs: Validated matches with bibliographic fields and directional evidence.
Depends: transport, comparison, identifiers, markup, notices and Python standard library.
"""

import json
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from threading import Lock
from urllib.parse import quote, urlencode
from xml.etree import ElementTree

from ..comparison import real_abstract
from ..identifiers import normalize_doi, normalize_pmid
from ..markup import plain_text
from ..notices import Evidence, crossref_evidence, pubmed_evidence
from ..transport import BeforeSend, Request, Transport, exchange, retry_delay
from .patience import Patience


@dataclass(frozen=True, slots=True)
class RateLimiter:
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    _times: deque = field(default_factory=deque, init=False, repr=False)
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)
    _crossref: deque = field(default_factory=deque, init=False, repr=False)

    def acquire(self, limit: int, crossref: bool = False) -> None:
        times = self._crossref if crossref else self._times
        with self._lock:
            while True:
                now = self.clock()
                while times and now >= times[0] + 1:
                    times.popleft()
                if len(times) < limit:
                    times.append(now)
                    return
                self.sleep(times[0] + 1 - now)


@dataclass(frozen=True, slots=True)
class Match:
    title: str | None
    abstract: str | None
    doi: str | None
    pmid: str | None
    evidence: Evidence


def _text(element: ElementTree.Element | None) -> str | None:
    if element is None:
        return None
    return " ".join("".join(element.itertext()).split()) or None


def _articles(content: bytes) -> Iterable[Match]:
    # PubMed includes a public DTD. Reject entity declarations before XML expansion.
    if b"<!ENTITY" in content or b"\x00" in content:
        raise ValueError("Unsafe XML")
    root = ElementTree.fromstring(content.decode("utf-8"))
    if root.tag != "PubmedArticleSet" or root.find("ERROR") is not None:
        raise ValueError("Unexpected PubMed reply")
    for article in root.iter("PubmedArticle"):
        citation = article.find("MedlineCitation")
        if citation is None:
            continue
        pmid = normalize_pmid(citation.findtext("PMID"))
        if not pmid:
            continue
        title = _text(citation.find("Article/ArticleTitle"))
        sections = citation.findall("Article/Abstract/AbstractText")
        parts = []
        for section in sections:
            label = section.get("Label")
            text = _text(section) or ""
            parts.append(f"{label}: {text}" if label else text)
        abstract = " ".join(parts).strip()
        doi = normalize_doi(
            article.findtext("PubmedData/ArticleIdList/ArticleId[@IdType='doi']")
        )
        if not doi:
            doi = normalize_doi(
                citation.findtext("Article/ELocationID[@EIdType='doi']")
            )
        yield Match(title, real_abstract(abstract), doi, pmid, pubmed_evidence(article))


@dataclass(frozen=True, slots=True)
class Sources:
    transport: Transport = field(repr=False)
    limiter: RateLimiter
    ncbi_key: str | None = field(default=None, repr=False)
    cancelled: Callable[[], bool] = field(default=lambda: False, repr=False)
    # Without it, every group gets all of its attempts.
    patience: Patience | None = field(default=None, repr=False)

    def _read(self, request: Request, *, crossref: bool = False) -> bytes | None:
        service = "crossref" if crossref else "pubmed"
        patience = self.patience
        for attempt in range(4):
            if self.cancelled() or (patience and patience.is_spent(service)):
                return None
            self.limiter.acquire(
                1 if crossref else 10 if self.ncbi_key else 3, crossref
            )
            if self.cancelled():
                return None
            sent_at = self.limiter.clock()
            try:
                response = exchange(self.transport, request)
            except BeforeSend:
                response = None
            if (
                response is not None
                and response.status != 429
                and response.status < 500
            ):
                if patience:
                    patience.answered(service)
                return response.body if response.status == 200 else None
            if patience:
                patience.lose(service, self.limiter.clock() - sent_at)
            if attempt == 3 or self.cancelled():
                return None
            delay = retry_delay(response.retry_after if response else None, attempt)
            if patience:
                # Asking before the service allows it is not an option: stop instead.
                if patience.failed[service] + delay >= patience.limit:
                    patience.give_up(service)
                    return None
                patience.lose(service, delay)
            if delay > 86400:
                return None
            while delay > 0 and not self.cancelled():
                step = min(delay, 0.25) if self.limiter.sleep is time.sleep else delay
                self.limiter.sleep(step)
                delay -= step
        return None

    def _pubmed(self, endpoint: str, **parameters: str) -> bytes | None:
        if self.ncbi_key:
            parameters["api_key"] = self.ncbi_key
        query = urlencode({"db": "pubmed", **parameters})
        path = f"/entrez/eutils/{endpoint}.fcgi"
        body = None
        headers = {}
        if len(path) + len(query) > 1800:
            body = query.encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            path += "?" + query
        return self._read(
            Request("eutils.ncbi.nlm.nih.gov", path, body, headers, 16 << 20)
        )

    def search(self, group: tuple[str, ...]) -> tuple[str, ...] | None:
        term = " OR ".join(f'"{doi}"[doi]' for doi in group)
        content = self._pubmed("esearch", term=term, retmode="json", retmax="10000")
        try:
            result = json.loads(content)["esearchresult"]
            matches = result["idlist"]
            if not isinstance(matches, list) or str(len(matches)) != str(
                result["count"]
            ):
                return None
            if any(
                not isinstance(value, str) or normalize_pmid(value) != value
                for value in matches
            ):
                return None
            return tuple(matches)
        except (ValueError, TypeError, KeyError, RecursionError):
            return None

    def fetch(self, group: tuple[str, ...]) -> dict[str, Match] | None:
        content = self._pubmed("efetch", id=",".join(group), retmode="xml")
        if content is None:
            return None
        try:
            return {
                item.pmid: item for item in _articles(content) if item.pmid in group
            }
        except (ElementTree.ParseError, ValueError, RecursionError):
            return None

    def crossref(self, group: tuple[str, ...]) -> dict[str, Match] | None:
        single = "," in group[0]
        if single:
            path = "/works/" + quote(group[0], safe="")
        else:
            filters = ",".join(f"doi:{doi}" for doi in group)
            path = "/works?" + urlencode({"filter": filters, "rows": len(group)})
        content = self._read(
            Request("api.crossref.org", path, limit=16 << 20), crossref=True
        )
        try:
            message = json.loads(content)["message"]
            items = [message] if single else message["items"]
            if not isinstance(items, list):
                return None
            found = {}
            for work in items:
                if not isinstance(work, dict) or not isinstance(work.get("DOI"), str):
                    return None
                doi = normalize_doi(work["DOI"])
                if doi not in group:
                    continue
                titles = work.get("title", [])
                abstract = work.get("abstract", "")
                if not isinstance(titles, list) or not isinstance(abstract, str):
                    continue
                if titles and not isinstance(titles[0], str):
                    continue
                title = plain_text(titles[0]) if titles else None
                found[doi] = Match(
                    title or None,
                    real_abstract(plain_text(abstract)),
                    doi,
                    None,
                    crossref_evidence(work),
                )
            return found
        except (KeyError, TypeError, ValueError, RecursionError):
            return None
