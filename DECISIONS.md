# Architectural Decision Records (ADRs)

This file tracks key architectural decisions, alternatives considered, and rationales.

---

## ADR-001: FastAPI Backend with Decoupled Service & Storage Interfaces
- **Decision**: Use FastAPI with Pydantic v2 and clean abstract interfaces (`MetadataStore`, `VectorStore`, `LexicalStore`, `GraphStore`, `EmbeddingProvider`, `LLMProvider`).
- **Alternatives Considered**: Django REST Framework, monolithic Next.js API routes.
- **Rationale**: Keeps the intelligence engine decoupled from the web UI so future VS Code extension and CLI clients can consume the same REST + SSE APIs.

## ADR-002: React + Vite + TypeScript + Tailwind CSS Frontend
- **Decision**: Build the V1 web application with React 19, Vite, TypeScript, and Tailwind CSS v4.
- **Alternatives Considered**: Next.js App Router.
- **Rationale**: Lower RAM footprint on the 16 GB CPU-only development machine, faster HMR on Windows/WSL, and clean SPA separation from the Python FastAPI backend.

## ADR-003: Zero-Docker Local-First Storage Stack (SQLite + Qdrant Local + NetworkX + BM25)
- **Decision**: Use SQLite (WAL mode) for relational metadata, Qdrant local disk mode for dense vectors, serialized code-tokenized BM25 for lexical search, and NetworkX (atomic JSON persistence) for graphs.
- **Alternatives Considered**: PostgreSQL + pgvector, Neo4j, Elasticsearch, Redis.
- **Rationale**: Eliminates heavyweight infrastructure and mandatory Docker overhead in V1 while keeping every store behind an ABC for seamless future upgrades (e.g., NetworkX → Neo4j).

## ADR-004: CPU-Friendly Embeddings (FastEmbed) + Cloud-First Configurable LLMs (with Ollama Fallback)
- **Decision**: Default to `FastEmbed` (`BAAI/bge-small-en-v1.5`, ONNX CPU) for embeddings; configure Gemini / Groq / OpenRouter via `.env` for reasoning and classification, with local Ollama retained as an optional fallback provider.
- **Alternatives Considered**: Local PyTorch SentenceTransformers, single-provider cloud lock-in.
- **Rationale**: FastEmbed runs quantized ONNX models quickly on CPU without GPU or PyTorch memory bloat, while role-separated cloud LLM APIs provide fast reasoning without sacrificing local-first indexing or provider independence.

## ADR-005: Single-User Local Workspace for V1
- **Decision**: Operate as a single-user local workspace without an authentication wall in V1, with optional `GITHUB_TOKEN` in `.env` for private repositories and higher GitHub API rate limits.
- **Alternatives Considered**: Multi-user OAuth + session management in V1.
- **Rationale**: Avoids unnecessary auth complexity while preserving clean extensibility for multi-user support later.

## ADR-006: Honest Confidence-Tagged AST Symbol Resolution
- **Decision**: Use `py-tree-sitter` prebuilt grammar wheels for Python, JavaScript, TypeScript, C, C++, and Java, and tag all resolved edges as `static`, `heuristic`, or `unresolved` with explicit confidence scores.
- **Alternatives Considered**: Regex-only extraction, claiming compiler-grade resolution from ASTs alone.
- **Rationale**: Tree-sitter provides accurate syntax-level structure across languages on Windows/WSL without C++ compilation, while explicit confidence tagging prevents silently fabricating false graph relationships.

## ADR-007: Initial Evaluation Targets (Phase 11)
- **Decision**: Build initial 54-question golden Q&A datasets against `psf/requests` (Python) and `colinhacks/zod` (`v3`, TypeScript) with independent retrieval (`eval_retrieval.py`) and generation (`eval_generation.py`) evaluation scripts.
- **Alternatives Considered**: Large monorepos like `scikit-learn` as the very first target.
- **Rationale**: Compact, well-structured Python and TypeScript repositories validate multi-language AST parsing, cross-file resolution, and hybrid + graph retrieval rapidly on CPU hardware.

## ADR-008: Versioned Local Qdrant Collections & O(K) SQLite Chunk Hydration
- **Decision**: Version local Qdrant collection names by `(repo_id, vector_dim, hash(model_id))` and hydrate retrieved chunks via targeted SQLite `IN (...)` batch queries (`get_chunks_by_ids`, `get_files_by_ids`, `get_symbols_by_ids`).
- **Alternatives Considered**: Reusing identical local Qdrant collection names after deletion (broken on Windows embedded QdrantLocal during dimension migration) and loading all repo files/symbols on every query.
- **Rationale**: Ensures clean embedding-model migrations on Windows and keeps online query hydration complexity O(K) independent of total repository size.

## ADR-009: In-Process Concurrency Locks & Sliding-Window Rate Limiting (V1)
- **Decision**: Enforce per-repository indexing mutual exclusion via `IndexingLockManager` (`409 Conflict`) and protect expensive chat/indexing endpoints via an in-memory `SlidingWindowRateLimiter` (`429 Too Many Requests`).
- **Alternatives Considered**: Introducing Redis + Celery in V1.
- **Rationale**: Prevents indexing race conditions and runaway API calls while honoring V1's zero-Docker, low-RAM constraint.
