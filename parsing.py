"""Shared document-parsing helpers for LandingAI ADE.

ADE parses at most 100 pages per document, so anything longer must be split
into <=100-page parts, parsed separately, and stitched back together. This
module wraps that so both the offline corpus parser and the online /upload
route go through the same path.
"""

import logging
from pathlib import Path
from tempfile import TemporaryDirectory

logger = logging.getLogger(__name__)

MAX_PAGES = 100


def _pdf_page_count(path: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(path)).pages)


def _split_pdf(path: Path, max_pages: int, out_dir: Path) -> list[Path]:
    """Split a PDF into consecutive parts of at most `max_pages` pages each."""
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(str(path))
    parts: list[Path] = []
    for start in range(0, len(reader.pages), max_pages):
        writer = PdfWriter()
        for page in reader.pages[start : start + max_pages]:
            writer.add_page(page)
        part_path = out_dir / f"part_{start // max_pages:03d}.pdf"
        with open(part_path, "wb") as f:
            writer.write(f)
        parts.append(part_path)
    return parts


def parse_document(client, path, max_pages: int = MAX_PAGES) -> str | None:
    """Parse a document to markdown, splitting PDFs that exceed the page limit.

    Non-PDF inputs (images, docx) are parsed directly — images are single-page
    and docx page counts aren't well-defined without rendering, so they rely on
    ADE's own handling. Returns the concatenated markdown, or None if empty.
    """
    path = Path(path)

    if path.suffix.lower() == ".pdf":
        try:
            n_pages = _pdf_page_count(path)
        except Exception as e:  # unreadable/encrypted — let ADE try the whole file
            logger.warning("Could not read page count for %s: %s", path.name, e)
            n_pages = 0

        if n_pages > max_pages:
            logger.info(
                "%s has %d pages; splitting into %d-page part(s)",
                path.name, n_pages, max_pages,
            )
            with TemporaryDirectory() as tmp:
                parts = _split_pdf(path, max_pages, Path(tmp))
                md_parts: list[str] = []
                for i, part in enumerate(parts, 1):
                    logger.info("Parsing part %d/%d of %s", i, len(parts), path.name)
                    resp = client.parse(document=part)
                    md_parts.append(getattr(resp, "markdown", "") or "")
            joined = "\n\n".join(p for p in md_parts if p)
            return joined or None

    resp = client.parse(document=path)
    return getattr(resp, "markdown", None)
