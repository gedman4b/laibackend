"""Offline stage 1: parse a corpus of documents into markdown.

Walks an input directory, runs each supported file through LandingAI ADE (the
same parser used by the /upload route), and writes a `.md` file mirroring the
input's relative path. Idempotent: skips files whose markdown already exists.

Usage:
    python offline/parse_corpus.py --input corpus/ --output markdown/
"""

import argparse
import logging
from pathlib import Path

from dotenv import load_dotenv
import os
import sys

from landingai_ade import LandingAIADE

# Allow importing parsing.py from the repo root when run as a script.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parsing import parse_document

load_dotenv(override=True)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tiff"}


def parse_corpus(input_dir: Path, output_dir: Path, overwrite: bool = False) -> None:
    api_key = os.getenv("VISION_AGENT_API_KEY")
    if not api_key:
        raise RuntimeError("VISION_AGENT_API_KEY environment variable not configured")

    client = LandingAIADE(apikey=api_key)

    files = [p for p in input_dir.rglob("*") if p.suffix.lower() in SUPPORTED_SUFFIXES]
    logger.info("Found %d document(s) under %s", len(files), input_dir)

    for src in files:
        rel = src.relative_to(input_dir).with_suffix(".md")
        dst = output_dir / rel
        if dst.exists() and not overwrite:
            logger.info("Skip (already parsed): %s", rel)
            continue

        logger.info("Parsing %s", rel)
        try:
            markdown = parse_document(client, src)
            if not markdown:
                logger.warning("No markdown returned for %s, skipping", rel)
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(markdown, encoding="utf-8")
        except Exception as e:  # keep going on a bad doc rather than aborting the batch
            logger.error("Failed to parse %s: %s", rel, e)

    logger.info("Done. Markdown written to %s", output_dir)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, type=Path, help="Directory of source documents")
    ap.add_argument("--output", required=True, type=Path, help="Directory to write markdown to")
    ap.add_argument("--overwrite", action="store_true", help="Re-parse files even if .md exists")
    args = ap.parse_args()
    parse_corpus(args.input, args.output, args.overwrite)
