# System Architecture

This document describes the delivered architecture of the **Codebase Intelligence Platform** (Graph-Augmented Agentic RAG).

---

## 1. High-Level Pipeline Overview

The platform exposes a decoupled FastAPI intelligence engine (`backend/app/`) consumed by a React 19 + TypeScript SPA (`frontend/`) and ready for future VS Code extension or CLI clients.

### A. Offline / Incremental Indexing Pipeline
1. **Repository Ingestion** (`app/ingestion/`): `GitHubClient` (metadata & branches with optional `GITHUB_TOKEN`) and `GitManager` (GitPython clone/fetch/checkout, transient credential stripping, working-tree size limits, and Windows-safe `safe_rmtree` cleanup).
2. **File Filtering** (`app/ingestion/file_filter.py`): `.gitignore` compliance (`pathspec`), binary/vendored/lockfile/generated-artifact exclusion, configurable size/file caps, SHA-256 content deduplication, and `LanguageRegistry`.
3. **AST Parsing** (`app/parsers/`): Modular `py-tree-sitter` `ParserRegistry` covering **Python, JavaScript, TypeScript/TSX, C, C++, and Java**.
4. **Contextual AST Chunking (cAST)** (`app/chunking/cast_chunker.py`): Logical function/class/method/module chunking with parent context headers, hierarchical splitting for oversized units (`*_summary` + child `parent_chunk_id` links), and structured Markdown/config chunking.
5. **Cross-File Symbol Resolution** (`app/symbols/`): Per-repo `SymbolTable` and `CrossFileSymbolResolver` tagging every relation as `static`, `heuristic`, or `unresolved` with explicit confidence scores (never fabricating edges for unresolved targets).
6. **Dependency & Call Graph** (`app/graph/`, `app/storage/networkx_store.py`): NetworkX `MultiDiGraph` behind `GraphStore` ABC, persisted atomically via temp-file + `os.replace` JSON.
7. **Embedding & Lexical Indexing** (`app/embeddings/`, `app/storage/`): CPU-friendly `FastEmbedProvider` (`BAAI/bge-small-en-v1.5`, lazy-loaded ONNX) + optional `OllamaEmbeddingProvider`, SQLite `embedding_cache` (`CachedEmbedder`), versioned local-disk `QdrantVectorStore` supporting model/dimension migration, and code-tokenized gzip-persisted `BM25LexicalStore`.
8. **Incremental Git-Diff Sync & Recovery** (`app/indexing/incremental.py`, `app/indexing/pipeline.py`): Compares `last_indexed_commit_sha` against latest branch HEAD via `git diff --name-status -M`, selectively re-parses and re-embeds only changed files, invalidates and re-resolves 1-hop reverse-dependent files when signatures/exports change, verifies cross-store integrity (`check_consistency`), and provides `full_reindex` recovery.

### B. Online Query & Agentic Pipeline
1. **Query Classification** (`app/agents/classifier.py`): Deterministic-first routing across 7 intents (`symbol_lookup`, `semantic_search`, `execution_flow`, `dependency_analysis`, `impact_analysis`, `architecture`, `debugging`) with SQLite symbol extraction and optional LLM classifier fallback.
2. **Retrieval Planning & Parallel Retrieval** (`app/agents/workflow.py`, `app/retrieval/`): Concurrent lexical (`BM25` + symbol lookup) and semantic (`Qdrant` dense vectors) search via `ThreadPoolExecutor`, with O(K) targeted SQLite chunk hydration (`get_chunks_by_ids`, `get_files_by_ids`, `get_symbols_by_ids`).
3. **Reciprocal Rank Fusion & Reranking** (`app/retrieval/fusion.py`, `app/reranking/`): Weighted RRF followed by lazy CPU cross-encoder reranking (`CrossEncoderReranker`) with automatic `HeuristicReranker` fallback.
4. **Graph-Guided Expansion** (`app/retrieval/graph_retriever.py`, `app/graph/traversal.py`): Bounded BFS/DFS for callers, callees, execution flows (cycle detection + high-fan-in utility pruning), reverse dependencies, and impact analysis.
5. **Context Assembly & Streaming Generation** (`app/agents/context_builder.py`, `app/providers/`): Token-budgeted context assembly and role-routed streaming LLM generation (`GeminiProvider`, `GroqProvider`, `OpenRouterProvider`, optional `OllamaLLMProvider`, plus grounded `evidence_fallback` when offline).
6. **Citation Validation** (`app/agents/citation_validator.py`): Deterministic verification of all cited file paths and line ranges against SQLite metadata, rejecting fabricated paths or out-of-bounds line numbers.

---

## 2. Storage Architecture

All storage engines sit behind abstract interfaces in `backend/app/storage/interfaces.py`:

| Interface | V1 Adapter | Persistence Location | Purpose |
|---|---|---|---|
| `MetadataStore` | `SQLiteMetadataStore` (WAL + `synchronous=NORMAL`) | `data/metadata.db` | Repositories, indexing jobs, files, symbols, chunks, relations, embedding cache, chat sessions & messages |
| `VectorStore` | `QdrantVectorStore` (local on-disk mode) | `data/qdrant/` | Dense embeddings with payload metadata filters & versioned dimension migration |
| `LexicalStore` | `BM25LexicalStore` (code-aware tokenizer) | `data/bm25/` | Exact identifier, camelCase/snake_case, and lexical search |
| `GraphStore` | `NetworkXGraphStore` (`MultiDiGraph`) | `data/graphs/` | Typed directed dependency & function call graph (swappable for Neo4j) |

---

## 3. Security, Concurrency & Resource Hardening

- **No hardcoded credentials**: All API keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `GITHUB_TOKEN`) load strictly from `.env` via Pydantic `BaseSettings`; `GitManager` strips tokens from `.git/config` immediately after clone/fetch.
- **Path traversal & input validation**: `safe_resolve_path` enforces containment inside repository roots on all code viewer, indexing, and citation reads; `validate_github_repo_url` enforces HTTPS `github.com` URLs; SQLite column updates are strictly whitelisted.
- **Concurrency protection**: `IndexingLockManager` (`app/core/locks.py`) prevents duplicate simultaneous indexing/sync jobs on the same repository (returning HTTP `409 Conflict`) and always releases locks in `finally` blocks.
- **Rate limiting**: `SlidingWindowRateLimiter` (`app/core/rate_limit.py`) protects expensive chat and indexing endpoints with configurable per-minute limits (`RATE_LIMIT_REQUESTS_PER_MINUTE`, HTTP `429`).
- **Lifecycle safety**: FastAPI lifespan cleanly calls `AppContainer.close()` to release local Qdrant file handles on shutdown.
