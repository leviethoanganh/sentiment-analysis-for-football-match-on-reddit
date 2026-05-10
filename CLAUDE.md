# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

SC4021 Information Retrieval (AY 25/26 Sem 2) — a Football Sentiment Analysis Platform. Users search Reddit football discussions; the system returns posts with nested comment-level sentiment and aspect-based sentiment analysis (ABSA).

## Running the Project

**Full stack via Docker (recommended):**
```bash
docker-compose up --build
```
Services: Solr on port 8983, backend on port 8000, frontend on port 5173.

**Local development (without Docker):**
```bash
# Backend (from /backend)
npm install
npm start          # nodemon index.ts, port 8000

# Frontend (from /frontend)
npm install
npm run dev        # Vite dev server, port 5173
```

**Frontend build/lint:**
```bash
cd frontend
npm run build      # TypeScript compile + Vite build
npm run lint       # ESLint
npm run preview    # Preview production build
```

## Architecture

### Data Flow
1. Reddit CSV data (`reddit-scrape-data/`) → Python scripts in `indexing/` convert to JSON with sentiment scores → indexed into Apache Solr
2. Frontend (`POST /search`) → Backend (`backend/index.ts`) constructs Solr query → Solr returns documents → Backend enriches with sentiment stats → Frontend renders

### Backend (`backend/index.ts`)
Single Express server, one primary endpoint:

**`POST /search`** — accepts `{ query, source, start_date, end_date, aspect, aspect_sentiment }` and translates them into a Solr `edismax` query. Returns up to 50 posts sorted by `num_comments` descending, plus `recordCount` and `spellcheck` collations.

The backend reads `comments_scored` from Solr (stored as a stringified Python list of JSON objects) and parses it with a custom regex-based parser (not `JSON.parse`) because the data uses Python dict syntax with single quotes.

### Frontend (`frontend/src/`)
React 18 + TypeScript, Vite, Tailwind CSS 4, Radix UI.

- **`app/App.tsx`** — root component; owns all search state and the fetch call to the backend
- **`app/components/`** — UI components: `SearchBar`, `AdvancedFilters`, `ResultsPanel`, `CommentCard`, `StatsModal`, `SpellCheck`, `SuggestionPills`, `TopBar`, `PreferencesMenu`
- Path alias `@` resolves to `src/`
- Theme (light/dark/system) managed via `PreferencesMenu` with `localStorage`

### Solr Schema (`indexing/build/solr_config/schema.xml`)
Key fields: `id`, `title`, `author`, `content` (post body), `subreddit`, `upvotes`, `num_comments`, `datetime` (ISO), `comments_raw`, `comments_scored`, `sentiment_label`.

The `preprocess_text` field type uses whitespace tokenizer + lowercase + stopwords + Snowball stemmer + synonym expansion. Copy fields (`title`, `content`, `comments_raw`) feed into `text` for broad search.

### Sentiment Classification (`classification/`)
Standalone FastAPI service (not wired into `docker-compose.yml`). Pre-scores comments using BERT + RoBERTa sarcasm detection; scores are stored in Solr's `comments_scored` field and read at query time — no live inference during search.

### Indexing Pipeline (`indexing/`)
- `convert_to_json.py` — CSV → Solr JSON
- `processor.py` — extracts team/subreddit metadata for filter dropdowns
- Outputs: `football_index_scored.json`, `filter_options.json`

## Key Technical Notes

- **Comment parsing**: `comments_scored` is stored as a Python-style list string. The backend parses it with a custom function, not `JSON.parse`. If comment data changes format, update the parser in `backend/index.ts`.
- **ABSA filtering**: `aspect` + `aspect_sentiment` are applied client-side after Solr returns results (not as Solr `fq` filters), because ABSA data lives inside the nested `comments_scored` string.
- **Solr URL**: In Docker, backend uses `http://solr:8983`; locally it should be `http://localhost:8983`. Controlled by environment variable `SOLR_URL` in `backend/index.ts`.
- **No tests** exist in this repository currently.
