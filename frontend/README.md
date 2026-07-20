# SEC Filing Intelligence — frontend

Next.js UI for grounded Q&A over SEC filings. Talks to the FastAPI backend
(`../index.py`): search a company, select filings by form type and year, and
chat with answers grounded in — and cited from — the selected filings.

## Run

```bash
cd frontend
npm install
cp .env.local.example .env.local   # point NEXT_PUBLIC_API_URL at the backend
npm run dev                        # http://localhost:3000
```

The backend must be running (`uvicorn index:app --port 8000` from the repo
root) with `ANTHROPIC_API_KEY` and `SEC_USER_AGENT` set, and `FRONTEND_URL`
set to `http://localhost:3000` for CORS.

## Architecture

- **Company / Filings** (left) — `/companies` and `/filings` hit SEC EDGAR.
- **Chat** (center) — posts to `/ask`, which fetches the selected filings as
  markdown, loads them whole into Claude Opus 4.8 with prompt caching, and
  returns an answer with citations.
- **Sources** (right) — renders the citation spans Claude returned.
