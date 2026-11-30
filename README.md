# SayOnceKirana — Voice-First Shop Memory

Voice-first billing and inventory assistant for Indian kirana shops. Speak in Hindi, English, or regional languages — unknown items ask once for a rate or match, remember the answer for future bills, and compute totals deterministically in code.

## Architecture
- **Backend (`backend/`)**: Python, FastAPI, LangGraph (`SqliteSaver` checkpointer), SQLite (all tables scoped by `shop_id`), Pydantic, `rapidfuzz`, `indic-transliteration`.
- **Frontend (`frontend/`)**: React + Vite + TypeScript + Tailwind CSS PWA with 16 kHz mono WAV browser recording (`Web Audio API`), EN/HI toggle, interactive question chips, draft bill card, UPI QR, and "Learned" undo toast, served via Nginx in Docker.
- **Multimodal LLM (`LLMClient`)**: Single `classify` call (audio or text + draft context) + batched `phrase_questions` + ReAct Manage agent (`langchain.agents.create_agent`). Supports:
  - **Mock mode (`LLM_PROVIDER=mock`)**: zero API key needed (used by tests & offline demos).
  - **Free-tier Gemini Audio (`LLM_PROVIDER=openai`)**: Google AI Studio (`gemini-flash-lite-latest` / `gemini-2.5-flash`) via OpenAI-compatible endpoint `https://generativelanguage.googleapis.com/v1beta/openai/`.
- **Embeddings (`EmbeddingProvider`)**: `BAAI/bge-m3` (`EMBEDDING_PROVIDER=bge-m3`) or deterministic offline hash embeddings (`EMBEDDING_PROVIDER=mock`).

## Workflow

```mermaid
flowchart TD
    User["User: 16kHz WAV Audio / Text / UI Action"] --> Frontend["React PWA (Nginx :5173)"]
    Frontend -->|"POST /api/turn or /api/turn/json"| API["FastAPI Backend (:8000)"]

    API -->|"mode=manage + text"| ManageDirect["ManageAgentService (ReAct Tools)"]
    ManageDirect -->|"update_item / delete_item"| ConfirmCard["Pending Confirmation Card"]
    ManageDirect -->|"read / add / sales / customers"| Response["TurnResponse JSON"]
    ConfirmCard --> Response

    API -->|"BillingGraphService (LangGraph + SqliteSaver)"| Classify["classify: Multimodal LLM or UI Action"]

    Classify -->|"new_bill"| AddItems["add_items"]
    AddItems --> Resolve["resolve: Exact, Alias, Fuzzy & Embedding Match"]

    Classify -->|"answer"| ApplyAnswers["apply_answers: Bind Rate / Match & Learn Alias"]
    Classify -->|"edit"| ApplyEdits["apply_edits: Update / Remove Draft Lines"]

    Resolve --> RouteMut{"Open Questions?"}
    ApplyAnswers --> RouteMut
    ApplyEdits --> RouteMut

    RouteMut -->|"Yes"| Ask["ask: Batched phrase_questions"]
    RouteMut -->|"No"| Present["present: Deterministic Totals + UPI QR"]

    Classify -->|"confirm_blocked"| Ask
    Classify -->|"confirm"| Commit["commit: Save Bill, Learn Aliases & Update Stock"]
    Classify -->|"bill_pay"| BillPay["bill_pay: Mark Bill Paid"]
    Classify -->|"add_to_credit"| AddCredit["add_to_credit: Record Customer Khata"]
    Classify -->|"manage"| ManageNode["manage_agent: ManageAgentService"]
    Classify -->|"cancel"| Cancel["cancel: Clear Draft"]
    Classify -->|"unclear"| Clarify["clarify: Prompt Again"]

    Ask --> Response
    Present --> Response
    Commit --> DB[("SQLite kirana.db - shop_id scoped")]
    BillPay --> DB
    AddCredit --> DB
    Commit --> Response
    BillPay --> Response
    AddCredit --> Response
    ManageNode --> Response
    Cancel --> Response
    Clarify --> Response
```

---

## Quick Start (Docker Compose — Recommended)

### 1. Configure Environment
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
To use the free Google AI Studio Multimodal Audio LLM:
1. Get an API key from Google AI Studio (`https://aistudio.google.com/`).
2. Update `.env`:
```env
LLM_PROVIDER=openai
LLM_API_KEY=your_gemini_api_key_here
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-flash-lite-latest
```
Leave `LLM_PROVIDER=mock` (or skip creating `.env`) to run completely offline with no API key.

> **Missing API key log:** If `LLM_API_KEY` is not configured (empty or omitted), the backend falls back to `MockLLMClient` and logs an error in the backend logs (`docker compose logs backend`) on startup:
> ```text
> ERROR:     app.providers - LLM_API_KEY is not provided (LLM_PROVIDER='mock'); falling back to MockLLMClient.
> ```
>
> **What is `MockLLMClient`?** `MockLLMClient` is a deterministic, rule-based offline client used for tests and API-key-free demos. It can parse structured **text** billing commands (e.g. `"1 kg chana dal aur aadha kilo cheeni"`), inline prices, bill edits (`remove`, `set/change qty`, `set/change price`), answers to open questions, post-confirm payment/credit intents, Hindi/English question phrasing, and offline manage commands. However, it **cannot transcribe audio** (voice recordings return `unclear`) or understand arbitrary natural language — set `LLM_PROVIDER=openai` with a valid `LLM_API_KEY` for voice input and full LLM support.

### 2. Build & Start Services
```bash
docker compose up -d --build
```
- **Frontend**: `http://localhost:5173` (Nginx serves the built SPA and proxies `/api/*` to `backend:8000`)
- **Backend API**: `http://localhost:8000` (health check: `http://localhost:8000/api/health`)

> **Database initialization:** Runtime database files (`backend/data/`) and debug audio (`debug_audio/`) are excluded from Git. On first startup, the backend automatically creates `./backend/data/kirana.db` and initializes all tables, persisting data across container restarts via the `./backend/data:/app/data` volume mount.

### Useful Docker Commands
```bash
# Check status and logs
docker compose ps
docker compose logs -f

# Stop services
docker compose down
```

---

## Local Development Setup (Without Docker)

### Prerequisites
- Python `>=3.11`
- Node.js `>=20` and `npm`

### 1. Configure Environment
```bash
cp .env.example .env
```

### 2. Backend (FastAPI)
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend (Vite PWA)
In a separate terminal:
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` (Vite proxies `/api/*` requests to `http://127.0.0.1:8000`).

---

## Running Tests & Builds

### Backend Tests
With Docker running:
```bash
docker compose exec backend pytest -v -s
```
Or locally inside your Python environment:
```bash
cd backend
pytest -v -s
```

### Frontend Type-Check & Production Build
```bash
cd frontend
npm run build
```
