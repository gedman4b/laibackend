"""Grounded chat over selected SEC filings, using Claude Opus 4.8.

Each selected filing is passed as a `document` content block with citations
enabled, so Claude returns exact cited spans (which feed the UI's sources
panel). The filings are anchored to the first user turn and marked with
cache_control, so the (large, stable) filing text is prompt-cached across every
follow-up question in the conversation — the mechanism that makes loading whole
filings into context affordable.
"""

import os
import logging

import anthropic

logger = logging.getLogger(__name__)

MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-4-8")
# Guardrail: refuse selections whose combined prompt exceeds this budget, so the
# user deselects filings rather than hitting a context-window error mid-answer.
MAX_CONTEXT_TOKENS = int(os.getenv("MAX_CONTEXT_TOKENS", "800000"))

SYSTEM = (
    "You are SEC Filing Intelligence, an assistant that answers questions using "
    "the SEC filings provided as documents. Ground every factual claim in the "
    "filings and cite the specific text you used. Report exact figures with their "
    "units and period. If the answer is not present in the provided filings, say "
    "so plainly rather than guessing. Be precise, neutral, and concise."
)

_client = anthropic.Anthropic()  # resolves ANTHROPIC_API_KEY / ant profile


def _build_messages(question: str, documents: list[dict], history: list[dict]) -> list[dict]:
    """Anchor the filing documents to the first user turn for a stable cache prefix.

    `documents`: [{"title": str, "markdown": str}]
    `history`:   [{"role": "user"|"assistant", "content": str}] prior turns
    """
    turns = list(history) + [{"role": "user", "content": question}]
    messages: list[dict] = []
    for idx, turn in enumerate(turns):
        if idx == 0 and turn["role"] == "user":
            content = [
                {
                    "type": "document",
                    "source": {"type": "text", "media_type": "text/plain", "data": doc["markdown"]},
                    "title": doc["title"],
                    "citations": {"enabled": True},
                }
                for doc in documents
            ]
            if content:
                # Cache everything up to and including the last filing.
                content[-1]["cache_control"] = {"type": "ephemeral"}
            content.append({"type": "text", "text": turn["content"]})
            messages.append({"role": "user", "content": content})
        else:
            messages.append({"role": turn["role"], "content": turn["content"]})
    return messages


def count_tokens(question: str, documents: list[dict], history: list[dict]) -> int:
    resp = _client.messages.count_tokens(
        model=MODEL,
        system=SYSTEM,
        messages=_build_messages(question, documents, history),
    )
    return resp.input_tokens


def answer(question: str, documents: list[dict], history: list[dict] | None = None):
    """Return (answer_text, sources, usage) for a grounded question."""
    messages = _build_messages(question, documents, history or [])
    resp = _client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=SYSTEM,
        messages=messages,
    )

    answer_text = ""
    sources: list[dict] = []
    for block in resp.content:
        if block.type != "text":
            continue
        answer_text += block.text
        for cit in (block.citations or []):
            sources.append({
                "document_title": getattr(cit, "document_title", None),
                "document_index": getattr(cit, "document_index", None),
                "cited_text": getattr(cit, "cited_text", None),
                "start_char_index": getattr(cit, "start_char_index", None),
                "end_char_index": getattr(cit, "end_char_index", None),
            })

    usage = {
        "input_tokens": resp.usage.input_tokens,
        "output_tokens": resp.usage.output_tokens,
        "cache_read_input_tokens": getattr(resp.usage, "cache_read_input_tokens", 0),
        "cache_creation_input_tokens": getattr(resp.usage, "cache_creation_input_tokens", 0),
    }
    return answer_text, sources, usage
