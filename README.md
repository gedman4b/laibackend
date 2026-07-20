# SEC Filing Intelligence

Grounded financial Q&A over SEC filings. Pick a company and its filings, then
chat — every answer is grounded in, and cited from, the selected filings.

## Architecture

**Frontend** (`frontend/`) — CompanyPicker → FilingList → Chat ↔ Sources.
Talks to the backend only through `lib/api.js`.

↓ `fetch`

**Backend** (`index.py`) — routes, dispatching to:

| Route | Handled by |
|---|---|
| `GET /companies`, `GET /filings` | `edgar.py` — SEC EDGAR client |
| `POST /ask` (the live path) | `edgar.py` (fetch filings) → `chat_agent.py` (Claude Opus 4.8, citations, caching) |
| `POST /upload` (legacy) | `parsing.py` — LandingAI ADE + page-splitting |
| `POST /chat`, `GET /search` (legacy) | `rag.py` — embeddings + cosine retrieval |

**The core design decision: no RAG, no vector database, for the main flow.**
Instead, the user's own **metadata selection** (company + form type + year)
determines exactly which filings load, and those filings are passed to
**Claude Opus 4.8 whole**, with:

- **Prompt caching** on the filing text, so follow-up questions in a
  conversation re-read the (large, stable) filings at ~0.1× cost.
- **Citations** enabled, so answers carry exact cited spans for the sources panel.
- A **token guardrail** (`MAX_CONTEXT_TOKENS`) that rejects selections too large
  to fit, rather than failing mid-answer.

A single 10-K is ~70–120k tokens; Claude's 1M context window comfortably holds
several years of filings. Embedding-based retrieval (`rag.py` + the `/search`
endpoint) exists as a separate, older pipeline for a different use case —
Q&A over an arbitrary uploaded document corpus that's too large to fit
whole — and remains as a fallback path, not the primary one.

## Repository layout

```
index.py                  FastAPI app: routes, request/response models, CORS
edgar.py                   SEC EDGAR client (company/filing lookup, HTML→markdown)
chat_agent.py              Claude Opus 4.8 grounded chat (citations, caching, token guardrail)
parsing.py                 LandingAI ADE wrapper with PDF page-splitting (legacy /upload path)
rag.py                     Embedding + cosine-retrieval helpers (legacy RAG path)
offline/
  parse_corpus.py          Offline stage 1: batch-parse a document corpus to markdown (ADE)
  build_index.py           Offline stage 2: chunk + embed the markdown corpus into an index
frontend/
  app/                     Next.js App Router: layout, page, global styles
  components/              CompanyPicker, FilingList, Chat, Sources, Markdown
  lib/api.js               Thin fetch wrapper for the backend API
```

## Backend

### `index.py` — the FastAPI app

Wires everything together: defines the app, CORS middleware (origin from
`FRONTEND_URL`), Pydantic request/response models, and every route.

| Endpoint | Purpose |
|---|---|
| `GET /companies?q=` | Search SEC EDGAR by ticker or company name → `edgar.search_companies` |
| `GET /filings?cik=&forms=&year_from=&year_to=` | List a company's filings → `edgar.list_filings` |
| `POST /ask` | **The main flow.** Fetches the selected filings via `edgar.fetch_markdown`, checks the combined size with `chat_agent.count_tokens` against `MAX_CONTEXT_TOKENS`, then answers with `chat_agent.answer` (Claude, with citations) |
| `POST /upload` | Legacy: upload a PDF/DOCX/image, parse it with LandingAI ADE via `parsing.parse_document`, store it in memory |
| `POST /chat` | Legacy: chat over the uploaded document (or, if none was uploaded, over the RAG corpus index via `rag.py`); answers via Claude (same `ANTHROPIC_API_KEY`/`ANTHROPIC_MODEL` as `/ask`) |
| `GET /search` | Debug-only (gated behind `ENABLE_DEBUG_ENDPOINTS`): returns raw retrieved chunks from the RAG index with no LLM generation, for inspecting retrieval quality |
| `GET /health`, `GET /` | Liveness check |

Errors from `/ask` are deliberately surfaced to the client as a generic
"our service is having system issues" message — the real exception is logged
server-side only, so internal details (stack traces, provider error payloads,
API key state) never reach the browser.

### `edgar.py` — SEC EDGAR client

- `search_companies(q, limit)` — matches a query against SEC's full
  ticker→CIK map (`_ticker_map()`, cached for the process lifetime).
- `list_filings(cik, forms, year_from, year_to, limit)` — pulls a company's
  filing history from EDGAR's submissions API and filters by form type/year.
- `fetch_markdown(cik, accession, primary_doc)` — downloads a filing's primary
  document (HTML) and converts it to markdown, **disk-cached** by CIK +
  accession under `EDGAR_CACHE_DIR`.
- `_clean_ixbrl(html)` — SEC filings are inline-XBRL: naively converting them
  to markdown dumps an XML declaration and thousands of hidden machine facts
  (FASB taxonomy URLs) at the top of the document. This strips that
  scaffolding with BeautifulSoup before markdown conversion, so the model
  isn't fed noise and citations quote real prose.

EDGAR filings are HTML, so this path never touches LandingAI ADE — no page
limit, no parse cost. SEC requires a descriptive `User-Agent` with contact
info on every request (`SEC_USER_AGENT`).

### `chat_agent.py` — Claude Opus 4.8 grounded chat

- `_build_messages(question, documents, history)` — builds the Messages API
  payload. Each selected filing becomes a `document` content block with
  `citations: {enabled: true}`, anchored to the **first** user turn with a
  `cache_control` breakpoint on the last filing — so the (large, stable)
  filing text is what gets prompt-cached, and every later turn in the
  conversation re-reads it at ~0.1× the input cost instead of full price.
- `count_tokens(...)` — calls `messages.count_tokens` so `/ask` can reject an
  over-budget selection *before* spending a real generation call.
- `answer(...)` — calls `messages.create`, then walks the response's `text`
  content blocks and their `citations` arrays into a flat `sources` list
  (`document_title`, `cited_text`, char offsets) for the frontend's sources
  panel, plus a `usage` dict including `cache_read_input_tokens` /
  `cache_creation_input_tokens` so the UI can show real cache economics.

### `parsing.py` — LandingAI ADE wrapper (legacy `/upload` path)

ADE parses at most 100 pages per document. `parse_document(client, path)`
checks the page count for PDFs and, if it exceeds the limit, splits the file
into ≤100-page parts with `pypdf` (`_split_pdf`), parses each part
separately, and stitches the markdown back together. Non-PDF inputs (images,
DOCX) are handed to ADE directly. Shared by both the `/upload` route and the
offline `parse_corpus.py` script.

### `rag.py` — embedding + retrieval (legacy RAG path)

A deliberately dependency-light vector store: embeddings live in a plain
numpy array (`embeddings.npy`) with a sidecar JSONL of chunk metadata
(`chunks.jsonl`), both under `INDEX_DIR`.

- `embed_texts(texts)` — batches texts to an embeddings endpoint
  (`EMBEDDING_URL`), returns L2-normalized vectors so a dot product is cosine
  similarity.
- `chunk_markdown(text, source)` — splits a markdown document into chunks on
  heading boundaries (or a max-char cap), tagging each with its source file
  and nearest heading.
- `Corpus` — loads the on-disk index once (`get_corpus()` is a process-wide
  singleton) and answers `retrieve(query, k)` with cosine top-k search.
- `build_context(chunks)` — formats retrieved chunks into a citable
  `[1] (file › heading)` text block for the legacy `/chat` endpoint.

Swappable: for a corpus beyond ~10⁵ chunks, replace `Corpus` with
pgvector/Chroma/Pinecone without touching any caller.

### `offline/` — the RAG indexing pipeline (two stages, run manually)

- **`parse_corpus.py`** — walks an input directory, parses every supported
  document (PDF/DOCX/image) to markdown via LandingAI ADE (through the same
  `parsing.parse_document` used by `/upload`), and writes a mirrored `.md`
  file per input. Idempotent — skips files already parsed unless
  `--overwrite` is passed.
- **`build_index.py`** — reads every `.md` file, chunks it with
  `rag.chunk_markdown`, embeds the chunks in batches with `rag.embed_texts`,
  and writes the index (`embeddings.npy` + `chunks.jsonl`) that `rag.py`
  loads at query time.

```bash
python offline/parse_corpus.py --input corpus/ --output markdown/
python offline/build_index.py --markdown markdown/
```

## Frontend (`frontend/`, Next.js App Router)

Three-panel UI: company/filings picker (left), chat (center, the widest
column), sources (right).

- **`app/layout.jsx`** — root HTML shell; sets the page `<title>`/description
  and imports global styles.
- **`app/page.jsx`** — the top-level page component. Owns all shared state
  (selected company, selected filings, message history, sources, usage,
  loading/error) and wires the four components together; `handleSend` is
  what actually calls the backend's `/ask`.
- **`app/globals.css`** — the entire design system: CSS variables, the
  three-column grid layout, chat bubble styles, and the `.markdown` rendering
  styles shared by chat answers and cited passages.
- **`components/CompanyPicker.jsx`** — debounced company search box; calls
  `searchCompanies` and renders the ticker/name dropdown.
- **`components/FilingList.jsx`** — once a company is picked, lists its
  filings (`listFilings`) with form-type filter chips (10-K/10-Q/8-K) and
  checkboxes that build the `selected` filings array passed up to `page.jsx`.
- **`components/Chat.jsx`** — the message thread and composer. Renders
  assistant answers through `Markdown`; user messages stay plain text.
  Disables sending until at least one filing is selected.
- **`components/Sources.jsx`** — renders the citations returned by `/ask` as
  collapsible entries (collapsed by default), each showing the cited passage
  through `Markdown`, plus the token/cache usage footer.
- **`components/Markdown.jsx`** — shared `react-markdown` + `remark-gfm`
  wrapper used by both `Chat` and `Sources`, so headings, bold text, lists,
  and tables in Claude's responses (and in cited filing passages, which are
  often table rows) render as real HTML instead of literal markdown syntax.
- **`lib/api.js`** — the only place that knows the backend's base URL
  (`NEXT_PUBLIC_API_URL`, baked in at build time) and shapes the three fetch
  calls (`searchCompanies`, `listFilings`, `ask`).

See also [frontend/README.md](frontend/README.md) for frontend-specific run
instructions.

## Environment variables

See [`.env.example`](.env.example) for the full, commented list. The main
flow needs `ANTHROPIC_API_KEY`, `SEC_USER_AGENT`, and `FRONTEND_URL` (for
CORS); everything else has a sensible default or only matters for the legacy
`/upload`/`/chat`/`/search` paths.

## Run locally

```bash
uv pip install -r requirements.txt
cp .env.example .env    # set ANTHROPIC_API_KEY and SEC_USER_AGENT
uv run uvicorn index:app --port 8000
```

```bash
cd frontend && npm install && npm run dev   # http://localhost:3000
```

## Deploying (Vercel)

Both `index.py` (root) and `frontend/` deploy as separate Vercel projects.
Two things matter for the backend specifically:

- **`.vercelignore`** must exclude `.env` — `vercel deploy` does not reliably
  honor `.gitignore`, and a bundled `.env` combined with `load_dotenv()`
  would override the real dashboard-configured env vars at runtime.
- Set env vars via the Vercel dashboard/CLI for both **Production and
  Preview**, including `FRONTEND_URL` pointing at the frontend's actual
  deployed origin (required for CORS) and `EDGAR_CACHE_DIR=/tmp/edgar_cache`
  (only `/tmp` is writable in a Vercel serverless function).
