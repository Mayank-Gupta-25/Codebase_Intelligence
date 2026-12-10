# Development & Verification Guide

## Prerequisites

- **Python**: 3.12+
- **Node.js**: 22+ (with npm 10+)
- **Git**: 2.40+
- **Optional**: Local Ollama instance (if using Ollama as an LLM fallback or embedding provider)

---

## 1. Environment Configuration

Copy `.env.example` to `.env` in the repository root:

```powershell
Copy-Item .env.example .env
```

Recommended `.env` settings:
- Add at least one reasoning API key (`GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`) or run local Ollama.
- Optionally add `GITHUB_TOKEN` for private repositories and higher GitHub REST API rate limits.
- Optional: set absolute paths for `DATA_DIR`, `SQLITE_DB_PATH`, `QDRANT_PATH`, `REPOS_DIR`, `GRAPHS_DIR`, and `BM25_DIR` if you want `uvicorn` (run from `backend/`) and evaluation scripts (run from repo root) to share the exact same data folder.

---

## 2. Backend Setup & Verification

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Lint & Full Test Suite (Unit + API Integration)
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
ruff check app tests
python -m pytest tests -v
```

### Start Backend Server
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- Health check: `http://127.0.0.1:8000/api/v1/health`
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

---

## 3. Frontend Setup & Verification

```powershell
cd frontend
npm install
npm run typecheck
npm run test
npm run build
```

### Start Frontend Dev Server
```powershell
cd frontend
npm run dev
```
Open `http://localhost:5173` (Vite proxies `/api/*` to `http://127.0.0.1:8000`).

---

## 4. Running Evaluation Benchmarks (Manual)

From the repository root with your backend Python virtual environment active:

```powershell
# Retrieval evaluation (lexical, semantic, hybrid_rrf, hybrid_graph)
python evaluation/eval_retrieval.py --dataset evaluation/datasets/requests_golden_v1.json
python evaluation/eval_retrieval.py --dataset evaluation/datasets/zod_golden_v1.json --branch v3

# Generation evaluation (use --max-questions to stay within API rate limits)
python evaluation/eval_generation.py --dataset evaluation/datasets/requests_golden_v1.json --max-questions 18
python evaluation/eval_generation.py --dataset evaluation/datasets/zod_golden_v1.json --branch v3 --max-questions 18
```

Timestamped JSON and Markdown reports are written to `evaluation/reports/`.
