# NEET Chatbot 3.0

A multi-agent NEET preparation assistant. Flask backend, LangGraph agent routing, FAISS retrieval over
**your own** NCERT PDFs, and IBM watsonx.ai (Granite) as the intended production model.

Six agents: **Doubt Solver · NCERT Search · Previous Year Questions · Quiz Generator · Revision · Progress Tracker**.
https://ibm-project-chatbot.onrender.com
## What you get

| Area | Details |
|---|---|
| Model providers | `watsonx` (IBM Granite, production target), `groq` (development fallback), `none`. Chosen explicitly with `LLM_PROVIDER`. **Never switched silently.** If the chosen provider fails you see its error. |
| Transparency | Every response carries `provider` + `model` and the UI shows them as a badge. Retrieval-only answers say "no model used". |
| RAG | PDF → clean text (page-aware, running headers/footers and page numbers removed) → chunks → sentence-transformers embeddings → FAISS. Citations (title, PDF page, printed page label, excerpt) come from index metadata, never from model text. |
| Subjects | Biology, Physics, Chemistry. Subject filter in the UI applies to chat, quiz and revision. |
| Library | Upload NCERT / PYQ / reference PDFs in the UI, then **Rebuild index** (background job with progress). |
| History | Conversations are saved (SQLite) and can be reopened from the History drawer. |
| Dashboard | Quiz accuracy, per-subject bars, weak topics (<60%, ≥3 answers), study streak, recent quizzes. |
| Startup | Works with **no credentials** and without downloading any model. |

## Quick start

```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
# Optional, much smaller CPU-only PyTorch (recommended if you have no GPU):
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cp .env.example .env        # then edit it (see below)
python run.py               # http://127.0.0.1:5000
```

1. **Choose a model** in `.env`:
   - IBM Granite: `LLM_PROVIDER=watsonx`, plus `WATSONX_API_KEY`, `WATSONX_PROJECT_ID`, `WATSONX_URL` (your region), `WATSONX_MODEL_ID`.
   - Dev fallback: `LLM_PROVIDER=groq` and `GROQ_API_KEY`.
2. **Verify the provider with one real call** (nothing is mocked):
   ```bash
   python scripts/verify_provider.py
   ```
   It prints the provider, model and the model's actual reply, or the provider's actual error.
3. **Add books.** Open the **Library** tab, choose subject and type, upload PDFs, click **Rebuild index**.
   Or drop files into `books/<subject>/<type>/` (`ncert`, `pyq`, `reference`) and run `python scripts/build_index.py`.
   The first rebuild downloads the embedding model (needs internet once).
4. Ask questions.

## Agents and routing

A LangGraph `StateGraph` has a central **router** node that dispatches to one agent node. In *Auto* mode the router uses
deterministic keyword rules (testable, no extra LLM call); the **mode** dropdown next to the input forces a specific agent.

| Agent | Triggers (Auto) | Uses LLM | Behaviour |
|---|---|---|---|
| Doubt Solver | anything else | yes | Retrieves NCERT/reference passages, answers grounded in them, keeps conversation history. If no index exists it says the answer is **not grounded**. |
| NCERT Search | "which chapter…", "find … in NCERT" | no | Returns matching passages with title, page, excerpt. |
| PYQ | "previous year", "PYQ", "NEET 2019" | optional | Returns **only text found in PYQ PDFs you uploaded**. With none uploaded it says so. It never invents PYQs. "explain/solve" adds a clearly labelled AI explanation. |
| Quiz Generator | "quiz", "mcqs", "test me" | yes | MCQs generated from retrieved passages, validated (4 options, 1 answer), answers kept server-side until you submit. Labelled *AI-generated practice, not PYQs*. |
| Revision | "revise", "flashcards", "key points" | yes | Notes or flashcards from passages; "revise my weak topics" picks your weakest quiz topic. |
| Progress Tracker | "my progress", "how am I doing" | no | Deterministic analytics from stored quiz results and activity. |

Quiz and Revision refuse (with a clear message) when no relevant passage is found, rather than answering from nothing.

## Project layout

```
app/
  config.py            environment-driven settings
  llm/                 provider abstraction: base, watsonx, groq, factory
  rag/                 ingest (PDF → chunks), embeddings, FAISS store, library, RAGService
  agents/              base, prompts, six agents, graph.py (LangGraph router)
  services/            db (SQLite), memory (optional Redis), progress
  routes/              main, chat (+history), study (quiz/revision/progress), library
  templates/ static/   the original UI, extended (tabs, subject select, citations, dashboard, library)
scripts/               build_index.py, verify_provider.py
tests/                 pytest suite + UI smoke script
legacy/                v2 TF-IDF code, reference only
```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/chat` | `{text, subject, mode, conversation_id}` → `{text, agent, intent, provider, model, sources[], data, error, conversation_id}` (`/chat` still works) |
| GET / DELETE | `/api/conversations`, `/api/conversations/<id>` | history |
| POST | `/api/quiz/generate`, `/api/quiz/<id>/submit` | quiz |
| POST | `/api/revision` | notes / flashcards |
| GET | `/api/progress` | dashboard data |
| GET | `/api/library` · POST `/api/library/upload` · DELETE `/api/library/<id>` · POST `/api/library/rebuild` · GET `/api/library/status` | PDF management |
| GET | `/api/health`, `/api/model/status` | status (never returns secrets) |

## Security notes

- Secrets live only in `.env` (git-ignored). No keys appear in source.
- **Set `ADMIN_TOKEN` on any public deployment.** Without it anyone can upload, delete and rebuild. The Library tab has a token field.
- Set a real `FLASK_SECRET_KEY`. Student identity is an anonymous signed cookie (no login); history and progress are per browser.
- Uploads: PDF magic-byte check, sanitised filenames, size limit (`MAX_UPLOAD_MB`).

## Testing

```bash
pip install -r requirements-dev.txt
pytest                          # 52 tests
python tests/ui_smoke_fake.py   # headless-browser UI check (needs: playwright install chromium)
```

**What is and is not verified.** The automated tests use a *fake* LLM and a *fake* hashing embedder, so they verify
application logic: routing, PDF cleaning and page-accurate chunking, FAISS build/search/filtering/persistence,
provider selection (including no silent switching), quiz parsing/grading, progress maths, HTTP behaviour, auth, and the UI wiring.
They do **not** verify: real watsonx.ai or Groq responses, real sentence-transformers embedding quality, or
retrieval-threshold tuning on your actual PDFs. Run `scripts/verify_provider.py` for the first, and spot-check a few
questions against your books for the others.

## Deployment

Vercel is no longer suitable: PyTorch + FAISS exceed its function size limit, and the app needs a persistent disk for the
index and SQLite database. Use a container host (Render, Railway, Fly.io, a VM):

```bash
docker build -t neet-bot .
docker run -p 8000:8000 --env-file .env -v neet_data:/app/data -v neet_books:/app/books neet-bot
```

Or `gunicorn -w 1 --threads 8 -t 180 run:app` (see `Procfile`). Keep **one worker**: the index and embedding model live in
process memory. Mount persistent storage for `data/` and `books/`, set the env vars from `.env.example` in your host's
dashboard (never commit `.env`), and set `ADMIN_TOKEN`.

## Migrating from v2

- The 17 MB `book_index.pkl` and the TF-IDF code are replaced by FAISS (`data/vector_store/`, JSON metadata, no pickle). The old files
  are not in this repo; `legacy/` holds the old code for reference.
- Old index chunks had generic book names (e.g. `ilovepdf_merged_compressed`) and no subject, so they were not migrated. Re-upload
  the PDFs with a proper title and subject to get meaningful citations.
- v2's `LLM_MODEL` env var is still read as the Groq model if `GROQ_MODEL` is unset. Set `LLM_PROVIDER=groq` to keep using Groq.
- Redis is now opt-in (`REDIS_ENABLED=true`); durable history is in SQLite.

## Known limitations

- Scanned (image-only) PDFs have no text layer; they are reported with a warning and need OCR first.
- "Page" is the PDF page index; the printed page label is shown when it differs.
- Citations list the passages the model was **shown**; the model is asked to cite `[S1]`, but cannot be forced to use them correctly. Verify important answers.
- Keyword routing is intentionally simple; use the mode dropdown when Auto guesses wrong.
- Chemistry formulas and Physics equations in PDFs may extract imperfectly (pypdf is text-only).
- The default `RETRIEVAL_MIN_SCORE=0.25` is a starting point for all-MiniLM-L6-v2; tune it on your books.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "No model configured" banner | Set `LLM_PROVIDER` and that provider's keys in `.env`, restart, run `scripts/verify_provider.py`. |
| watsonx error mentions model/project | Check `WATSONX_MODEL_ID` is available in your region, `WATSONX_URL` matches your region, and the project has a watsonx.ai Runtime instance. |
| "Could not load embedding model" | First run needs internet to download it; or set `EMBEDDING_MODEL` to a local path. |
| Answers say "not found in books" | Index not built, wrong subject filter, or `RETRIEVAL_MIN_SCORE` too high. |
| Changed `EMBEDDING_MODEL` | Rebuild the index (the dashboard/status shows a stale-model flag). |




