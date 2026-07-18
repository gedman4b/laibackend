"""Shared retrieval-augmented-generation helpers.

Used by both the offline indexer (offline/build_index.py) and the online API
(index.py). The vector store is a simple on-disk numpy array with a sidecar
JSONL of chunk metadata. This is deliberately dependency-light; for a large
corpus swap `Corpus` for pgvector / Chroma / Pinecone without touching callers.
"""

import os
import json
import logging
from pathlib import Path
from functools import lru_cache

import httpx
import numpy as np

logger = logging.getLogger(__name__)

INDEX_DIR = Path(os.getenv("INDEX_DIR", "index_data"))
EMBEDDINGS_PATH = INDEX_DIR / "embeddings.npy"
CHUNKS_PATH = INDEX_DIR / "chunks.jsonl"

EMBEDDING_URL = os.getenv("EMBEDDING_URL")        # e.g. https://gateway/v1/embeddings
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
API_KEY = os.getenv("API_KEY")


def embed_texts(texts: list[str]) -> np.ndarray:
    """Embed a batch of texts and return L2-normalized vectors (N x D float32).

    Normalizing here means a dot product == cosine similarity at query time.
    """
    if not EMBEDDING_URL:
        raise RuntimeError("EMBEDDING_URL environment variable not configured")

    with httpx.Client(timeout=60.0) as client:
        resp = client.post(
            EMBEDDING_URL,
            headers={
                "Authorization": f"Bearer {API_KEY}",
                "Content-Type": "application/json",
            },
            json={"model": EMBEDDING_MODEL, "input": texts},
        )
        resp.raise_for_status()
        data = resp.json()

    vecs = np.array([row["embedding"] for row in data["data"]], dtype=np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms


def chunk_markdown(text: str, source: str, max_chars: int = 1500) -> list[dict]:
    """Split a markdown document into chunks, breaking on headings.

    Each chunk carries its source filename and the nearest heading so the online
    stage can cite where an answer came from. Simple by design — good enough to
    keep related prose together; upgrade to a token-aware splitter if needed.
    """
    chunks: list[dict] = []
    current_heading = ""
    buf: list[str] = []
    buf_len = 0

    def flush():
        nonlocal buf, buf_len
        body = "\n".join(buf).strip()
        if body:
            chunks.append({"source": source, "heading": current_heading, "text": body})
        buf, buf_len = [], 0

    for line in text.splitlines():
        is_heading = line.lstrip().startswith("#")
        # Start a new chunk at a heading boundary or when the buffer is full.
        if is_heading or buf_len + len(line) > max_chars:
            flush()
            if is_heading:
                current_heading = line.lstrip("# ").strip()
        buf.append(line)
        buf_len += len(line) + 1

    flush()
    return chunks


class Corpus:
    """In-memory view over the on-disk index. Loaded once at startup."""

    def __init__(self, embeddings: np.ndarray, chunks: list[dict]):
        self.embeddings = embeddings
        self.chunks = chunks

    @classmethod
    def load(cls) -> "Corpus":
        if not EMBEDDINGS_PATH.exists() or not CHUNKS_PATH.exists():
            raise FileNotFoundError(
                f"No index found in {INDEX_DIR}. Run offline/build_index.py first."
            )
        embeddings = np.load(EMBEDDINGS_PATH)
        with open(CHUNKS_PATH, encoding="utf-8") as f:
            chunks = [json.loads(line) for line in f]
        logger.info("Loaded corpus index: %d chunks", len(chunks))
        return cls(embeddings, chunks)

    def retrieve(self, query: str, k: int = 5) -> list[dict]:
        """Return the k most similar chunks, each with a `score` field."""
        q = embed_texts([query])[0]
        sims = self.embeddings @ q  # cosine, since everything is normalized
        top = np.argsort(-sims)[:k]
        return [{**self.chunks[i], "score": float(sims[i])} for i in top]


@lru_cache(maxsize=1)
def get_corpus() -> Corpus:
    """Process-wide singleton so the index is loaded from disk only once."""
    return Corpus.load()


def build_context(chunks: list[dict]) -> str:
    """Format retrieved chunks into a prompt-ready, citable context block."""
    parts = []
    for i, c in enumerate(chunks, 1):
        label = c["source"]
        if c.get("heading"):
            label += f" › {c['heading']}"
        parts.append(f"[{i}] ({label})\n{c['text']}")
    return "\n\n---\n\n".join(parts)
