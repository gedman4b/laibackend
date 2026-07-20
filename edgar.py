"""SEC EDGAR client: company lookup, filing listing, and HTML→markdown fetch.

EDGAR filings are HTML, so we convert them to markdown directly (markdownify)
rather than through LandingAI ADE — no page limit, no parse cost. Fetched
markdown is cached on disk keyed by CIK + accession number.

SEC requires a descriptive User-Agent with contact info on every request; set
SEC_USER_AGENT in the environment (see the default below).
"""

import os
import re
import logging
from pathlib import Path
from functools import lru_cache

import httpx
from bs4 import BeautifulSoup, Comment, Declaration, Doctype, ProcessingInstruction
from markdownify import markdownify as html_to_md

logger = logging.getLogger(__name__)

SEC_USER_AGENT = os.getenv("SEC_USER_AGENT", "laibackend/0.1 (scottmraas@gmail.com)")
CACHE_DIR = Path(os.getenv("EDGAR_CACHE_DIR", "edgar_cache"))

_HEADERS = {"User-Agent": SEC_USER_AGENT, "Accept-Encoding": "gzip, deflate"}


def _client() -> httpx.Client:
    return httpx.Client(headers=_HEADERS, timeout=30.0, follow_redirects=True)


@lru_cache(maxsize=1)
def _ticker_map() -> list[dict]:
    """Full ticker→CIK map from SEC (cached for the process lifetime)."""
    with _client() as c:
        r = c.get("https://www.sec.gov/files/company_tickers.json")
        r.raise_for_status()
        data = r.json()
    return [
        {"cik": int(row["cik_str"]), "ticker": row["ticker"], "title": row["title"]}
        for row in data.values()
    ]


def search_companies(q: str, limit: int = 10) -> list[dict]:
    """Match a query against ticker symbol or company name."""
    q = q.strip().lower()
    if not q:
        return []
    results = [
        row for row in _ticker_map()
        if q in row["ticker"].lower() or q in row["title"].lower()
    ]
    # Exact ticker match first, then shorter names (usually the parent entity).
    results.sort(key=lambda r: (0 if r["ticker"].lower() == q else 1, len(r["title"])))
    return results[:limit]


def list_filings(
    cik: int,
    forms: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 100,
) -> list[dict]:
    """List a company's recent filings, optionally filtered by form and year."""
    cik10 = f"{int(cik):010d}"
    with _client() as c:
        r = c.get(f"https://data.sec.gov/submissions/CIK{cik10}.json")
        r.raise_for_status()
        data = r.json()

    recent = data["filings"]["recent"]
    forms_set = {f.upper() for f in forms} if forms else None
    out: list[dict] = []
    for i in range(len(recent["accessionNumber"])):
        form = recent["form"][i]
        if forms_set and form.upper() not in forms_set:
            continue
        filing_date = recent["filingDate"][i]
        year = int(filing_date[:4])
        if year_from and year < year_from:
            continue
        if year_to and year > year_to:
            continue
        primary_doc = recent["primaryDocument"][i]
        if not primary_doc:  # some rows (e.g. paper filings) have no document
            continue
        out.append({
            "cik": int(cik),
            "company": data.get("name"),
            "accession": recent["accessionNumber"][i],
            "form": form,
            "filing_date": filing_date,
            "year": year,
            "primary_doc": primary_doc,
            "description": recent["primaryDocDescription"][i],
        })
        if len(out) >= limit:
            break
    return out


def _clean_ixbrl(html: str) -> str:
    """Strip inline-XBRL scaffolding so only the readable document survives.

    EDGAR filings are iXBRL: the visible document is wrapped in tagging that,
    converted naively, dumps an XML declaration, a header of contexts/units, and
    thousands of hidden machine facts (FASB taxonomy URLs, etc.) at the top. We
    drop that scaffolding while keeping the text of inline facts (e.g. the actual
    dollar figures, which are wrapped in <ix:nonFraction>).
    """
    soup = BeautifulSoup(html, "html.parser")

    # XML/doctype declarations and processing instructions (the "xml version" line).
    for node in soup.find_all(
        string=lambda t: isinstance(t, (Declaration, Doctype, ProcessingInstruction, Comment))
    ):
        node.extract()

    # Non-visible scaffolding: the iXBRL header and hidden fact blocks.
    for tag in soup.find_all(["ix:header", "ix:hidden", "script", "style", "head"]):
        tag.decompose()

    # Explicitly hidden containers (that's where the machine facts live).
    # Decomposing a parent also removes matched children still in this snapshot,
    # leaving them with attrs=None — skip those to avoid a subscript error.
    for tag in soup.find_all(style=True):
        if tag.attrs is None:
            continue
        if "display:none" in tag.get("style", "").replace(" ", "").lower():
            tag.decompose()

    # Remaining inline-XBRL tags wrap real, visible values — keep the text, drop the tag.
    for tag in soup.find_all(lambda t: t.name and t.name.startswith("ix:")):
        tag.unwrap()

    return str(soup)


def _nodash(accession: str) -> str:
    return accession.replace("-", "")


def fetch_markdown(cik: int, accession: str, primary_doc: str) -> str:
    """Fetch a filing's primary document and return it as markdown (disk-cached)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"{int(cik)}_{_nodash(accession)}.md"
    if cache_file.exists():
        return cache_file.read_text(encoding="utf-8")

    url = (
        f"https://www.sec.gov/Archives/edgar/data/"
        f"{int(cik)}/{_nodash(accession)}/{primary_doc}"
    )
    logger.info("Fetching filing %s", url)
    with _client() as c:
        r = c.get(url)
        r.raise_for_status()
        html = r.text

    html = _clean_ixbrl(html)
    markdown = html_to_md(html, heading_style="ATX", strip=["script", "style"])
    markdown = re.sub(r"\n{3,}", "\n\n", markdown).strip()
    cache_file.write_text(markdown, encoding="utf-8")
    return markdown
