# SEC Filing Intelligence

Grounded financial Q&A over SEC filings. Pick a company and its filings, then
chat — every answer is grounded in, and cited from, the selected filings.

## How it works

The design deliberately avoids RAG / a vector database. Instead, the user's
**metadata selection** (company + form type + year) determines exactly which
filings load, and those filings are passed to **Claude Opus 4.8 whole**, with:

- **Prompt caching** on the filing text, so follow-up questions in a
  conversation re-read the (large, stable) filings at ~0.1× cost.
- **Citations** enabled, so answers carry exact cited spans for the sources panel.
- A **token guardrail** (`MAX_CONTEXT_TOKENS`) that rejects selections too large
  to fit, rather than failing mid-answer.

A single 10-K is ~70k tokens; Claude's 1M context window comfortably holds
several years of filings. Retrieval (the `/search` RAG pipeline) remains as a
fallback for cross-corpus questions that exceed the budget.

## Backend (FastAPI, `index.py`)

| Endpoint | Purpose |
|---|---|
| `GET /companies?q=` | Search SEC EDGAR by ticker or name |
| `GET /filings?cik=&forms=&year_from=&year_to=` | List a company's filings |
| `POST /ask` | Grounded chat over selected filings (Claude, with citations) |
| `POST /upload`, `POST /chat` | Legacy single-document flow (LandingAI ADE) |
| `GET /search` | RAG retrieval debug endpoint (gated) |

- [`edgar.py`](edgar.py) — EDGAR client: company lookup, filing listing,
  HTML→markdown fetch (disk-cached).
- [`chat_agent.py`](chat_agent.py) — Claude Opus 4.8 chat with document blocks,
  citations, prompt caching, and the token guardrail.

### Run

```bash
uv pip install -r requirements.txt
cp .env.example .env    # set ANTHROPIC_API_KEY and SEC_USER_AGENT
uv run uvicorn index:app --port 8000
```

## Frontend (Next.js, `frontend/`)

Three-panel UI — company/filings picker, chat, sources. See
[frontend/README.md](frontend/README.md).

```bash
cd frontend && npm install && npm run dev   # http://localhost:3000
```
