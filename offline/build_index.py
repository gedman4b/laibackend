"""Offline stage 2: chunk the markdown corpus and build the vector index.

Reads every `.md` produced by parse_corpus.py, splits each into chunks, embeds
them in batches, and writes the index (embeddings.npy + chunks.jsonl) that the
online API loads via rag.get_corpus().

Usage:
    python offline/build_index.py --markdown markdown/
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv
import numpy as np

# Allow importing rag.py from the repo root when run as a script.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

load_dotenv(override=True)

from rag import chunk_markdown, embed_texts, INDEX_DIR, EMBEDDINGS_PATH, CHUNKS_PATH  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

BATCH_SIZE = 64


def build_index(markdown_dir: Path) -> None:
    md_files = sorted(markdown_dir.rglob("*.md"))
    logger.info("Found %d markdown file(s)", len(md_files))

    all_chunks: list[dict] = []
    for md in md_files:
        source = str(md.relative_to(markdown_dir))
        text = md.read_text(encoding="utf-8")
        chunks = chunk_markdown(text, source=source)
        all_chunks.extend(chunks)
        logger.info("%s -> %d chunk(s)", source, len(chunks))

    if not all_chunks:
        logger.warning("No chunks to index. Did you run parse_corpus.py first?")
        return

    logger.info("Embedding %d chunk(s) in batches of %d", len(all_chunks), BATCH_SIZE)
    vectors: list[np.ndarray] = []
    for i in range(0, len(all_chunks), BATCH_SIZE):
        batch = all_chunks[i : i + BATCH_SIZE]
        vectors.append(embed_texts([c["text"] for c in batch]))
        logger.info("Embedded %d/%d", min(i + BATCH_SIZE, len(all_chunks)), len(all_chunks))

    embeddings = np.vstack(vectors)

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    np.save(EMBEDDINGS_PATH, embeddings)
    with open(CHUNKS_PATH, "w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    logger.info("Wrote index to %s (%d vectors, dim=%d)", INDEX_DIR, *embeddings.shape)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--markdown", required=True, type=Path, help="Directory of parsed .md files")
    args = ap.parse_args()
    build_index(args.markdown)
