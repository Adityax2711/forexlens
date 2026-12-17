# ForexLens

**See Beyond Exchange Rates.**

ForexLens is an intelligent Forex Cost Transparency Platform built for Indian consumers making international transactions. It helps answer one practical question before you pay:

> *"Before I make an international transaction, how much will it actually cost me, what charges am I paying, and is there a cheaper option?"*

---

## Core Modules

1. **Forex Cost Calculator** (`/calculator`)
   - Estimates total INR cost using exact Python `Decimal` arithmetic (`ROUND_HALF_UP`).
   - Separates four distinct concepts: **reference rate**, **estimated conversion rate**, **estimated INR total**, and **actual final settlement amount** (which is only known when posted by the issuing bank).
   - Breaks down converted principal, bank forex markup, foreign transaction fees (percentage/flat/min/max), GST (applied to bank markup and fees only, never principal), and user-declared extra charges.
   - Avoids double-counting for prepaid forex cards whose quoted rate already embeds the margin (`embedded_in_rate`).

2. **International Card Comparison** (`/compare`)
   - Ranks Indian debit, credit, and forex cards side by side for the exact same foreign transaction.
   - Highlights the lowest-cost option, displays the cost spread, and renders an overhead comparison chart.
   - Lists cards missing fee data for the chosen transaction type (e.g. ATM withdrawals) separately instead of guessing.

3. **AI Forex Financial Assistant** (`/assistant`)
   - Retrieval-Augmented Generation (RAG) grounded in stored financial documents and card fee schedules using BM25 retrieval (`app/services/rag.py`).
   - Provider-abstracted LLM layer (`gemini`, `openai`, or `none` for retrieval-only mode with zero API keys required).
   - Refuses to invent charges or guarantee settlement amounts, cites retrieved sources with verification status, and can explain any saved calculator result.

4. **Forex Rate & Fee Tracker** (`/tracker`)
   - Displays current INR reference rates against major currencies with 1D / 7D / 30D percentage changes.
   - Interactive Recharts historical charts (14D to 365D) with period high, low, and % change.
   - Per-user currency watchlist with configurable `alert_above` / `alert_below` thresholds and in-app notifications.
   - Tracks versioned bank fee-rule records with effective dates and verification status badges.

---

## Technology Stack

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, shadcn/ui-style primitives, React Router, Axios, TanStack Query, Recharts, Lucide React, Vitest + Testing Library.
- **Backend:** Python 3.12+/3.13, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Argon2id (`argon2-cffi`), PyJWT, HTTPX, Pytest.
- **Database & Cache:** PostgreSQL 16 (`psycopg` v3 driver) with SQLite fallback for zero-setup local dev/testing; Redis 7 with in-memory TTL fallback.
- **Infrastructure:** Docker, multi-stage Nginx frontend container, Docker Compose.

---

## Project Structure

```text
forexlens/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py
│   │   │   └── routes/
│   │   │       ├── auth.py
│   │   │       ├── forex.py
│   │   │       ├── cards.py
│   │   │       └── assistant_tracker.py
│   │   ├── core/            # config, security (Argon2 + JWT), cache, errors, rate-limit middleware
│   │   ├── data/            # reference_data.json, demo_data.json, knowledge/forex_basics.md
│   │   ├── database/        # session.py, seed.py
│   │   ├── integrations/    # frankfurter, exchangerate_api, demo_rates, llm (gemini/openai)
│   │   ├── models/          # reference.py, activity.py (16 relational tables)
│   │   ├── schemas/         # Pydantic v2 schemas (Decimal-preserving)
│   │   ├── services/        # calculator_engine, calculator_service, card_service, forex_service, tracker_service, rag, ai_service
│   │   └── main.py
│   ├── migrations/          # Alembic env.py + versions/0001_initial.py
│   ├── tests/               # test_engine.py, test_api.py, fakes.py
│   ├── alembic.ini
│   ├── Dockerfile
│   ├── docker-entrypoint.sh
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/             # Axios client + TypeScript API types
│   │   ├── components/      # ui primitives + responsive AppLayout
│   │   ├── context/         # AuthContext, ThemeContext (light/dark/system)
│   │   ├── lib/             # INR/number/pct/date formatters
│   │   ├── pages/           # Landing, Auth, Dashboard, Calculator, Compare, Assistant, Tracker, Profile
│   │   ├── test/            # Vitest setup + component tests
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── Dockerfile
│   ├── nginx.conf
│   ├── package.json
│   └── vite.config.ts
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Environment Variables

Copy `.env.example` to `.env` and set values as needed:

| Variable | Default | Purpose |
|---|---|---|
| `ENVIRONMENT` | `development` | `development`, `test`, or `production` |
| `SECRET_KEY` | *(required in prod/compose)* | JWT signing secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) |
| `DATABASE_URL` | `sqlite:///./forexlens_dev.db` | SQLAlchemy DB URL (`postgresql+psycopg://user:pass@host:5432/forexlens` for Postgres) |
| `REDIS_URL` | *(unset)* | Redis URL (falls back to in-memory TTL cache when unset/unreachable) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed browser origins |
| `RATE_PROVIDER` | `frankfurter` | `frankfurter` (free ECB reference rates), `exchangerate_api`, or `demo` |
| `EXCHANGERATE_API_KEY` | *(empty)* | Required only if `RATE_PROVIDER=exchangerate_api` |
| `ALLOW_DEMO_RATE_FALLBACK` | `false` | If `true`, serves labelled demo rates when live provider fails and no cached/stored rate exists |
| `LLM_PROVIDER` | `none` | `none` (retrieval-only mode), `gemini`, or `openai` |
| `LLM_MODEL` | *(provider default)* | Optional model override |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | *(empty)* | Required only when `LLM_PROVIDER` is `gemini` or `openai` |
| `VITE_API_BASE_URL` | `/api/v1` (or `http://127.0.0.1:8000/api/v1`) | Frontend API base URL |

---

## Running Locally

### Option A: Local Development (without Docker)

**1. Backend**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Run Alembic migrations (uses DATABASE_URL or defaults to SQLite forexlens_dev.db)
.\.venv\Scripts\alembic.exe upgrade head
# Start FastAPI server
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

**2. Frontend**
```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. Vite proxies `/api` requests to `http://127.0.0.1:8000`.

### Option B: Docker Compose (PostgreSQL + Redis + FastAPI + Nginx)

```bash
cp .env.example .env
# Edit .env and set a strong SECRET_KEY
docker compose up --build
```

- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000/api/v1/health`
- Interactive OpenAPI Docs: `http://localhost:8000/docs` (ReDoc: `http://localhost:8000/redoc`)

---

## Running Tests

**Backend (70 unit + integration tests):**
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```

**Frontend (TypeScript check + Vitest component tests + production build):**
```powershell
cd frontend
npm run typecheck
npm test
npm run build
```

---

## Data Honesty, Limitations & Incomplete Integrations

- **Bank fee verification status:** Seeded fee rules in `backend/app/data/reference_data.json` are explicitly marked `unverified` (gathered from secondary web summaries of bank MITC/KFS pages rather than direct official PDF ingestion), and illustrative debit/forex cards in `backend/app/data/demo_data.json` are marked `demo`. Promote rules to `verified` only after matching them against official bank schedule-of-charges documents.
- **Card-network conversion rates:** Visa and Mastercard do not provide free unauthenticated real-time settlement-rate APIs suitable for backend integration. ForexLens therefore uses reference rates (Frankfurter / ECB) as the estimated conversion rate unless the user enters a custom rate override, and clearly states that final bank settlement may differ.
- **LLM API credentials:** No LLM API keys are bundled. By default `LLM_PROVIDER=none`, so the AI assistant operates in deterministic retrieval-only mode with source citations. Set `LLM_PROVIDER=gemini` or `openai` with the corresponding API key to enable full generative synthesis over the retrieved chunks.
- **PostgreSQL & Docker daemon in this workspace:** The Docker daemon was not running on the build host, so `docker compose up --build` could not be executed live; however, Alembic migrations (`upgrade head`, `check`, `downgrade base`) and `docker compose config` syntax validation were verified.
