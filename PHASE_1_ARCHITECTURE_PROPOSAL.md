# Phase 1: Architecture and Project Planning

## Graph-Augmented Agentic RAG — Codebase Intelligence Platform

---

## 1. Greenfield Acknowledgement & Environment Inspection

This is a **greenfield project** — the repository currently contains no implementation.

Environment inspection of `c:\Users\mkg31\OneDrive\Desktop\Projects\Codebase_Intelligence` (read-only, without executing tests or starting services):

| Check | Result |
|---|---|
| **Workspace contents** | `.git/`, `prompt.txt` only (clean `main` branch synced with `origin/main`) |
| **OS & Hardware** | Windows 11 (WSL available), AMD Ryzen 5 7530U, 16 GB RAM, CPU-only, ~1 TB storage |
| **Git** | `2.50.0.windows.1` |
| **Python** | `3.12.0` |
| **Node.js / npm** | `v22.15.0` / `10.9.2` |
| **Ollama** | Client `0.40.21` installed (daemon not currently running) |

---

## 2. Project Understanding

We are building a **Graph-Augmented Agentic RAG Codebase Intelligence Platform** — not a generic document chatbot. Standard chunk-and-embed RAG fails on source code because code meaning depends on structural hierarchy (modules → classes → methods), cross-file imports, call graphs, and type/inheritance relationships.

The platform will provide:
1. **Structural Code Indexing**: GitHub ingestion, `.gitignore`-aware filtering, Tree-sitter AST parsing across 6 priority languages (Python, JavaScript, TypeScript, C, C++, Java), contextual AST chunking (cAST), cross-file symbol resolution with explicit confidence levels, and persistent dependency/call graphs.
2. **Hybrid + Graph-Guided Agentic Retrieval**: A LangGraph-orchestrated online pipeline combining code-aware BM25 lexical search, dense vector search, Reciprocal Rank Fusion (RRF), CPU-friendly reranking, and bounded multi-hop graph traversal (callers, callees, reverse dependencies, execution flows).
3. **Grounded, Citation-Validated Answers**: Streaming answers where every cited file path, line range, and code snippet is verified against indexed SQLite metadata.
4. **Incremental Git Indexing**: Commit-SHA diffing that selectively re-parses changed files, re-embeds only changed content hashes, and re-resolves dependent files when exported signatures change.
5. **Full-Stack Developer UI + Evaluation Framework**: A decoupled FastAPI backend (ready for future VS Code / CLI clients), a developer-focused TypeScript web app (Dashboard, Repo Manager, Codebase Chat, Code Viewer with citation navigation, Interactive Dependency Graph Explorer, Repository Explorer), and an offline evaluation suite measuring Retrieval (Recall@K, MRR, Precision@K) and Generation (faithfulness, citation accuracy, relevance, evidence coverage) independently.

---

## 3. Proposed System Architecture

```mermaid
flowchart TB
    subgraph Client["Web Frontend (React + TypeScript)"]
        UI_Dash[Dashboard & Repo Manager]
        UI_Chat[Codebase Chat + SSE]
        UI_Code[Code Viewer + Citations]
        UI_Graph[Interactive Graph Explorer]
        UI_Exp[Repository Explorer]
    end

    subgraph API["FastAPI Backend (Decoupled Intelligence Engine)"]
        REST[REST + SSE Endpoints]
        BG[Background Indexing Workers]
    end

    subgraph Indexing["Offline / Incremental Indexing Pipeline"]
        Ingest[GitPython + GitHub API]
        Filter[File Filter + .gitignore + Lang Detect]
        AST[Tree-sitter Parser Registry]
        Chunk[Contextual AST Chunker - cAST]
        Sym[Symbol Table & Cross-File Resolver]
        GraphB[NetworkX Graph Builder]
        Embed[Embedding Provider + Hash Cache]
        BM25B[Code-Aware BM25 Indexer]
    end

    subgraph Storage["Storage Layer (Behind Clean Interfaces)"]
        SQLite[(SQLite: Repos, Files, Symbols, Chunks, Jobs, Cache)]
        Qdrant[(Qdrant Local Disk: Dense Vectors)]
        BM25S[(Serialized BM25 Index)]
        GraphS[(Serialized NetworkX Graph JSON)]
    end

    subgraph Query["Online Query & LangGraph Agentic Pipeline"]
        Classify[Query Classifier - Deterministic + LLM Fallback]
        Plan[Retrieval Planner]
        Lex[Lexical / Symbol Search]
        Sem[Semantic Vector Search]
        GTrav[Bounded Graph Traversal]
        RRF[Reciprocal Rank Fusion]
        Rerank[CPU Cross-Encoder / Heuristic Reranker]
        Ctx[Context Assembler - Token Budgeted]
        LLM[LLM Provider - Streaming]
        Cite[Citation Validator]
    end

    Client <--> REST
    REST --> BG --> Indexing
    Indexing --> Storage
    REST --> Query
    Query <--> Storage
```

---

## 4. Recommended Technology Stack

| Layer | Technology | Justification |
|---|---|---|
| **Backend API** | **FastAPI** + Uvicorn + Pydantic v2 | Async-ready, native OpenAPI docs, SSE streaming support, strict typed schemas. |
| **AST Parsing** | **py-tree-sitter** (`tree-sitter` + prebuilt grammar wheels: `tree-sitter-python`, `-javascript`, `-typescript`, `-c`, `-cpp`, `-java`) | Prebuilt wheels work cleanly on Windows/WSL without C++ build toolchains; modular parser registry. |
| **Git Ingestion** | **GitPython** + `pathspec` + `httpx` | Programmatic clone/fetch/diff, exact `.gitignore` matching, GitHub REST API branch listing. |
| **Metadata DB** | **SQLite** (`sqlite3` / SQLAlchemy 2.0) | Zero-infrastructure, ACID transactions, low RAM footprint, ideal for single-node V1. |
| **Vector DB** | **Qdrant (local on-disk mode)** | Zero-Docker embedded persistence, rich payload metadata filtering, clean upgrade path to Qdrant server. |
| **Lexical Search** | **rank-bm25** with custom code tokenizer | Splits `camelCase`, `snake_case`, and dotted paths for accurate identifier and symbol lookup. |
| **Dependency Graph** | **NetworkX** (behind `GraphStore` ABC) | Fast in-memory BFS/DFS traversal for repo-scale graphs; JSON persistence; swappable for Neo4j later. |
| **Embeddings** | **FastEmbed** (ONNX CPU) + **Ollama** + optional API | FastEmbed runs quantized ONNX models (`BAAI/bge-small-en-v1.5`, `nomic-embed-text-v1.5`) fast on CPU without PyTorch bloat. |
| **Reranking** | **FastEmbed TextCrossEncoder** (ONNX CPU) + fallback | Lightweight CPU cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2` or `BAAI/bge-reranker-base`) with automatic RRF+heuristic fallback. |
| **Agent Orchestration** | **LangGraph** | Typed state machine, conditional routing, bounded iterative retrieval, built-in execution trace capture. |
| **LLM Providers** | Unified `LLMProvider` ABC: **Ollama**, **Gemini**, **Groq**, **OpenRouter** | Provider-agnostic, role-separated, local-first with optional free/API cloud tiers. |
| **Frontend** | **React 19 + Vite + TypeScript + Tailwind CSS** | Low RAM overhead vs. Next.js SSR, fast builds on Windows/WSL, clean API separation from FastAPI. |
| **Code Viewer** | **Shiki** (or `prism-react-renderer`) | Accurate syntax highlighting, line numbers, citation range highlighting, fraction of Monaco's memory footprint. |
| **Graph Visualization** | **Cytoscape.js** (`cytoscape` + `cytoscape-dagre`) | Handles hundreds of file/class/function nodes smoothly with zoom, pan, search, and neighborhood filtering. |
| **Testing** | **pytest** (backend), **Vitest** (frontend) | Written by agent, executed manually by the user per Section 16. |

---

## 5. Proposed Directory Structure

```text
Codebase_Intelligence/
├── README.md
├── ARCHITECTURE.md
├── DECISIONS.md
├── DEVELOPMENT.md
├── PROJECT_STATUS.md
├── .env.example
├── .gitignore
├── backend/
│   ├── requirements.txt
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory, lifespan, CORS, exception handlers
│   │   ├── api/
│   │   │   ├── router.py            # Root API router (/api/v1)
│   │   │   └── endpoints/
│   │   │       ├── health.py
│   │   │       ├── repositories.py  # Connect, branches, list, delete, stats
│   │   │       ├── indexing.py      # Start index, status, incremental sync, full reindex
│   │   │       ├── explorer.py      # Files, file content, symbols, symbol details
│   │   │       ├── graph.py         # Subgraphs, callers, callees, dependencies, impact
│   │   │       └── chat.py          # Query, SSE streaming, sessions, history
│   │   ├── config/
│   │   │   └── settings.py          # Pydantic BaseSettings (env-based, no hardcoded keys)
│   │   ├── core/
│   │   │   ├── exceptions.py        # Domain exceptions & centralized HTTP mapping
│   │   │   ├── logging.py           # Structured JSON/console logging
│   │   │   └── security.py          # Path traversal guards, repo URL & size validation
│   │   ├── schemas/                 # Pydantic request/response DTOs
│   │   ├── storage/
│   │   │   ├── interfaces.py        # MetadataStore, VectorStore, LexicalStore, GraphStore ABCs
│   │   │   ├── sqlite_store.py      # SQLite schema & repositories
│   │   │   ├── qdrant_store.py      # Qdrant local-mode adapter
│   │   │   ├── bm25_store.py        # Code-tokenized BM25 persistence
│   │   │   └── networkx_store.py    # NetworkX adapter + atomic JSON persistence
│   │   ├── ingestion/
│   │   │   ├── github_client.py     # Repo validation & branch listing
│   │   │   ├── git_manager.py       # Clone, fetch, diff, safe temp cleanup
│   │   │   └── file_filter.py       # .gitignore, binary/size/vendor filtering, language detect
│   │   ├── parsers/
│   │   │   ├── base.py              # LanguageParser ABC & normalized AST extraction models
│   │   │   ├── registry.py          # Modular extension-to-parser registry
│   │   │   ├── python_parser.py
│   │   │   ├── js_ts_parser.py
│   │   │   ├── c_cpp_parser.py
│   │   │   └── java_parser.py
│   │   ├── chunking/
│   │   │   └── cast_chunker.py      # Contextual AST chunker + hierarchical splitting
│   │   ├── symbols/
│   │   │   ├── symbol_table.py      # Per-repo symbol index
│   │   │   └── resolver.py          # Cross-file import, alias, call & inheritance resolver
│   │   ├── graph/
│   │   │   ├── builder.py           # Builds & updates typed directed graph
│   │   │   └── traversal.py         # Bounded BFS/DFS: callers, callees, flows, impact
│   │   ├── embeddings/
│   │   │   ├── base.py              # EmbeddingProvider ABC
│   │   │   ├── fastembed_provider.py
│   │   │   ├── ollama_provider.py
│   │   │   └── cache.py             # Content-hash embedding cache & dimension guard
│   │   ├── providers/
│   │   │   ├── base.py              # LLMProvider ABC (sync + stream, retries, timeouts)
│   │   │   ├── ollama_provider.py
│   │   │   ├── gemini_provider.py
│   │   │   ├── groq_provider.py
│   │   │   ├── openrouter_provider.py
│   │   │   └── registry.py          # Role-based provider routing
│   │   ├── retrieval/
│   │   │   ├── lexical.py           # BM25 + exact symbol & path lookup
│   │   │   ├── semantic.py          # Dense vector search + metadata filters
│   │   │   ├── graph_retriever.py   # Multi-hop graph expansion & pruning
│   │   │   └── fusion.py            # Reciprocal Rank Fusion (RRF)
│   │   ├── reranking/
│   │   │   ├── base.py              # Reranker ABC
│   │   │   ├── cross_encoder.py     # FastEmbed ONNX cross-encoder
│   │   │   └── heuristic.py         # Fallback reranker
│   │   ├── agents/
│   │   │   ├── state.py             # Typed LangGraph AgentState
│   │   │   ├── classifier.py        # Deterministic + optional LLM query classifier
│   │   │   ├── context_builder.py   # Token-budgeted context assembly
│   │   │   ├── citation_validator.py# Deterministic source-metadata verification
│   │   │   └── workflow.py          # Compiled LangGraph StateGraph
│   │   ├── indexing/
│   │   │   ├── pipeline.py          # Full indexing pipeline orchestrator
│   │   │   └── incremental.py       # Git-diff incremental indexing & dependency invalidation
│   │   ├── services/                # Application service layer coordinating subsystems
│   │   └── utils/                   # Hashing, tokenization, path normalization
│   └── tests/
│       ├── unit/
│       └── integration/
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   └── src/
│       ├── api/                     # Typed REST + SSE client
│       ├── components/              # Layout, CodeViewer, GraphCanvas, CitationBadge, etc.
│       ├── pages/                   # Dashboard, ConnectRepo, Chat, GraphExplorer, RepoExplorer
│       ├── hooks/
│       ├── types/
│       └── tests/
├── evaluation/
│   ├── datasets/                    # Golden Q&A JSONL datasets (50–100 Qs/repo)
│   ├── eval_retrieval.py            # Recall@K, MRR, Precision@K
│   ├── eval_generation.py           # Faithfulness, Citation Accuracy, Relevance, Coverage
│   └── reports/                     # Reproducible timestamped evaluation outputs
└── data/                            # Local runtime data (gitignored): repos, sqlite, qdrant, graphs
```

---

## 6. Database and Storage Design

All storage engines sit behind abstract interfaces in `app/storage/interfaces.py` and persist under a configurable `DATA_DIR` (default `./data/`).

### SQLite Relational Schema
- `repositories`: `id`, `name`, `url`, `default_branch`, `selected_branch`, `local_path`, `last_indexed_commit_sha`, `status`, `embedding_model`, `embedding_dim`, `file_count`, `symbol_count`, `edge_count`, `created_at`, `updated_at`.
- `indexing_jobs`: `id`, `repo_id`, `mode` (`full` | `incremental`), `status`, `stage`, `progress_pct`, `files_processed`, `files_total`, `commit_sha`, `error_message`, `started_at`, `completed_at`.
- `files`: `id`, `repo_id`, `path` (normalized POSIX relative), `language`, `size_bytes`, `line_count`, `content_hash`, `is_config_or_doc`, `updated_at`.
- `symbols`: `id`, `repo_id`, `file_id`, `name`, `qualified_name`, `symbol_type` (`module`, `class`, `function`, `method`, `interface`, `type`, `variable`), `parent_symbol_id`, `signature`, `start_line`, `end_line`, `start_byte`, `end_byte`, `docstring`.
- `chunks`: `id`, `repo_id`, `file_id`, `symbol_id`, `parent_chunk_id`, `chunk_type`, `content`, `context_header`, `content_hash`, `start_line`, `end_line`, `start_byte`, `end_byte`, `imports_json`, `references_json`, `token_estimate`.
- `symbol_relations`: `id`, `repo_id`, `source_symbol_id`, `target_symbol_id`, `target_raw_name`, `relation_type` (`IMPORTS`, `CALLS`, `INHERITS`, `REFERENCES`, `DEFINES`, `CONTAINS`), `resolution_status` (`static` | `heuristic` | `unresolved`), `confidence` (`0.0–1.0`), `source_file_id`, `line_number`.
- `embedding_cache`: `(content_hash, model_id)` → `vector_blob`, `dimension`, `created_at` (prevents re-embedding unchanged code across re-indexes).
- `chat_sessions` & `chat_messages`: persisted conversation history, citations JSON, and retrieval trace JSON.

### Qdrant (Local Disk Mode)
- Per-repository collection (or filtered collection keyed by `repo_id` + `embedding_model` + `embedding_dim`).
- Storing `(embedding_model, embedding_dim)` metadata ensures model changes trigger a clean collection migration instead of silent dimension mismatches.
- Payload: `repo_id`, `chunk_id`, `file_path`, `language`, `symbol_name`, `symbol_type`, `start_line`, `end_line`, `content_hash`.

### BM25 & NetworkX Persistence
- Per-repository BM25 corpus/index serialized under `data/bm25/<repo_id>.json.gz`.
- Per-repository NetworkX `MultiDiGraph` serialized via atomic temp-file + rename to `data/graphs/<repo_id>.json`.

---

## 7. AST Parsing, Contextual Chunking & Symbol Resolution Strategy

1. **Modular Parser Registry (`app/parsers/`)**:
   - Uses `py-tree-sitter` with dedicated language adapters for **Python, JavaScript, TypeScript, C, C++, and Java**.
   - Extracts functions, classes, methods, imports/exports, call sites, inheritance (`extends`/`implements`/base classes), type/variable declarations, exact line numbers, and byte offsets.
   - Non-AST important files (e.g., `pyproject.toml`, `package.json`, `Dockerfile`, `README.md`, YAML/JSON configs) are indexed via a structured document/config chunker so architectural context isn't lost.

2. **Contextual AST Chunking (cAST)**:
   - Primary chunk boundaries are logical AST units (functions, methods, classes, module top-level blocks).
   - **Parent context injection**: Small methods are embedded with a lightweight context header (file path, module/class signature, key imports) while preserving the exact verbatim snippet for display and citation.
   - **Hierarchical splitting**: Oversized classes/functions exceeding the target token limit (~512–768 tokens for CPU embedding models) are split along child AST boundaries (methods, nested blocks) with `parent_chunk_id` links back to the class/function summary chunk.

3. **Cross-File Symbol Resolution (Honest, Confidence-Tracked)**:
   - **Pass 1**: Build a per-repo symbol table mapping file paths, module paths, exported symbols, and qualified names.
   - **Pass 2**: Resolve imports (including relative imports and aliases like `import foo as bar` or `import { a as b } from './x'`), inheritance, and call sites using language-specific resolution rules.
   - Every edge is tagged with `resolution_status`:
     - `static` (confidence `1.0`): Exact module/import/same-scope match.
     - `heuristic` (confidence `0.5–0.8`): Unique name match across repo or receiver-type hint in dynamic languages (Python/JS).
     - `unresolved`: Stored in metadata without fabricating false graph edges.
   - Tree-sitter is syntax-level, not a full type-checking compiler; optional SCIP/LSP integration can be added later without changing the `SymbolResolver` interface.

---

## 8. Dependency and Call Graph Architecture

- Built on **NetworkX `MultiDiGraph`** behind a `GraphStore` abstraction (future-ready for Neo4j).
- **Node types**: `repository`, `file`, `module`, `class`, `function`, `method`, `symbol`.
- **Directed edge types**: `DEFINES`, `CONTAINS`, `IMPORTS`, `CALLS`, `INHERITS`, `REFERENCES` (with reverse-lookup helpers for `IMPORTED_BY` and `CALLED_BY` without duplicating conflicting state).
- **Traversal utilities (`app/graph/traversal.py`)**:
  - `get_callers(symbol_id, depth)` / `get_callees(symbol_id, depth)`
  - `get_file_dependencies(file_path, depth)` / `get_reverse_dependencies(file_path, depth)`
  - `trace_execution_flow(entry_symbol_id, max_depth, max_nodes)` — bounded BFS/DFS with cycle detection and utility-node pruning (excluding high-fan-in logging/formatting helpers from dominating the flow).
  - `analyze_impact(symbol_id, max_depth, max_nodes)` — reverse traversal of `CALLS`, `INHERITS`, and `IMPORTS` edges to identify potentially impacted callers and modules.

---

## 9. Hybrid Retrieval Pipeline

Three complementary retrievers run in parallel when planned:
1. **Lexical Retrieval**: Code-aware BM25 (splitting `camelCase`/`snake_case`) + exact SQLite symbol-name and file-path matching + optional language/path filters.
2. **Semantic Retrieval**: Dense vector search in Qdrant local mode using the configured embedding provider, supporting metadata filters.
3. **Graph Retrieval**: Takes seed symbols/files from lexical + semantic hits and expands via bounded traversal depending on query intent (outgoing `CALLS` for execution flow, incoming `CALLS`/`IMPORTS` for impact analysis, bidirectional `IMPORTS` for dependencies).

### Fusion & Reranking
- Lexical and semantic rankings are merged via **Reciprocal Rank Fusion (RRF)**: `score(d) = sum_i(w_i / (k + rank_i(d)))` with configurable weights `w_i` and `k=60`.
- Top-N fused candidates (e.g., top 25) pass through a configurable **CPU Cross-Encoder Reranker** (FastEmbed ONNX) with graceful fallback to RRF + symbol-match/graph-centrality scoring.

---

## 10. LangGraph Agentic Workflow

```mermaid
flowchart LR
    Q[User Query] --> C[Query Classifier]
    C --> P[Retrieval Planner]
    P --> Par[Parallel Retrieval: Lexical + Semantic]
    Par --> F[RRF Fusion]
    F --> R[Reranker]
    R --> Cond{Needs Graph Expansion?}
    Cond -- Yes --> G[Graph Traversal & Pruning]
    Cond -- No --> Ctx[Context Builder]
    G --> Ctx
    Ctx --> Suff{Sufficient Evidence? & iter < max_iter}
    Suff -- Refine Query --> P
    Suff -- Ready --> Gen[Answer Generator - Streaming]
    Gen --> Val[Citation Validator]
    Val --> Out[Final Grounded Response + Trace]
```

- **Query Classes**: `symbol_lookup`, `semantic_search`, `execution_flow`, `dependency_analysis`, `impact_analysis`, `architecture`, `debugging`.
- **Deterministic-first routing**: Straightforward patterns (e.g., `"where is X implemented"`, `"what calls X"`, `"which modules depend on X"`, exact symbol matches in SQLite) route deterministically with zero LLM overhead; ambiguous queries optionally use the lightweight classifier LLM role.
- **Bounded iterative retrieval**: Max 2 iterations to prevent infinite loops and excessive CPU latency.
- **Citation validation**: Every cited `(file_path, start_line, end_line)` is validated against SQLite `files` metadata and actual file line bounds. Invalid or unverified citations are stripped or flagged, and if evidence is insufficient, the agent explicitly states the limitation.

---

## 11. Incremental Git Indexing Strategy

1. Store `last_indexed_commit_sha` per repository after every successful full or incremental run.
2. On sync: `git fetch` → compare `HEAD` on selected branch against `last_indexed_commit_sha` using `git diff --name-status -M <old> <new>`.
3. Classify files into **Added**, **Modified**, **Deleted**, and **Renamed**.
4. **Dependency invalidation**: Before deleting/updating old symbols, query the graph for **1-hop reverse-dependent files** that import or reference modified/deleted/renamed symbols.
5. Re-parse only added/modified/renamed files; remove deleted files from SQLite, Qdrant, BM25, and NetworkX.
6. **Selective re-embedding**: Compute SHA-256 content hashes per chunk; reuse cached embeddings for unchanged chunks and embed only new/changed chunks.
7. Invalidate obsolete outgoing/incoming edges for changed files, then re-resolve relationships for changed files **plus** their affected reverse-dependent files.
8. Update BM25 index, atomically persist the NetworkX graph, and update `last_indexed_commit_sha` inside a transaction.
9. Provide a **full re-index** action and consistency check as a recovery mechanism.

---

## 12. CPU-Only & Free-Model Strategy

- **Zero GPU required**: FastEmbed (ONNX Runtime CPU) handles embeddings (`BAAI/bge-small-en-v1.5`, 384-dim, ~130 MB RAM) and optional cross-encoder reranking with quantized CPU execution.
- **Local-first, provider-independent**:
  - Core indexing, AST parsing, graph construction, lexical search, and semantic search work **100% locally without any external API keys**.
  - **Ollama** is the default local LLM provider (e.g., `qwen2.5-coder:7b` or `llama3.2:3b` for 16 GB RAM).
  - **Gemini API**, **Groq API**, and **OpenRouter** are supported as drop-in `.env`-configured providers for faster cloud reasoning without hardcoding free-tier assumptions.
- **Role separation**: `CLASSIFIER_PROVIDER`, `REASONING_PROVIDER`, `EMBEDDING_PROVIDER`, and `RERANKER_PROVIDER` are independently configurable.
- **Resource discipline**: Batched embedding (configurable batch size, e.g., 32), configurable max repo size & file size limits, bounded graph traversals, and lazy model loading so idle RAM stays low.

---

## 13. Key Technical Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **Dynamic language call resolution ambiguity** (Python/JS) | False graph edges or missed call chains | Separate `static` vs. `heuristic` vs. `unresolved` edges with confidence scores; never silently fabricate edges. |
| **CPU latency during initial indexing of large repos** | Slow embedding & parsing on 16 GB / CPU-only machine | FastEmbed ONNX batching, content-hash embedding cache, smart `.gitignore`/vendor filtering, configurable file/repo size caps, background progress streaming. |
| **Windows path & Git quirks** (backslash paths, long paths, file locks on `.git`) | Broken citations or failed repo cleanup | Normalize all stored paths to POSIX relative strings; enforce path-traversal checks; safe Windows retry/permission handler for repo cleanup. |
| **Embedding model changes breaking vector search** | Dimension mismatch or degraded similarity | Store `(embedding_model, embedding_dim)` per repo/collection and validate on startup/query; support clean re-embedding migration. |
| **LLM hallucinated citations or context overflow** | Unreliable answers | Token-budgeted context assembly + deterministic `CitationValidator` checking every cited path and line range against indexed metadata. |
| **Stale graph edges on signature/rename changes** | Broken impact & caller analysis | Incremental indexing explicitly invalidates and re-resolves 1-hop reverse-dependent files. |

---

## 14. Complete Implementation Roadmap

| Phase | Scope | Key Deliverable |
|---|---|---|
| **Phase 1** *(Current)* | Architecture, tech stack, schemas, LangGraph design, risks, roadmap | Approved architecture blueprint |
| **Phase 2** | Backend/frontend skeletons, config, SQLite schema, storage ABCs, logging, error handling, doc foundations | Runnable project skeleton |
| **Phase 3** | GitPython cloning, GitHub branch API, `.gitignore`/binary/size filtering, language detection | Repository ingestion subsystem |
| **Phase 4** | Tree-sitter parser registry (6 languages), symbol extraction, cAST chunking, persistence | Structured source-code indexer |
| **Phase 5** | Symbol tables, cross-file resolution, NetworkX graph builder, traversal & JSON persistence | Persistent dependency & call graph |
| **Phase 6** | FastEmbed/Ollama embeddings, hash cache, Qdrant local, code-BM25, RRF, CPU reranker | Hybrid retrieval engine |
| **Phase 7** | Query classifier, LangGraph workflow, graph-guided expansion, LLM providers, citation validator | Codebase intelligence engine |
| **Phase 8** | Git diff engine, selective re-parsing/re-embedding, dependency invalidation, recovery | Incremental Git indexing |
| **Phase 9** | FastAPI REST + SSE endpoints, background job runner, full service integration, OpenAPI docs | Complete backend API |
| **Phase 10** | React + TS UI: Dashboard, Repo Manager, Chat + SSE, Code Viewer, Cytoscape Graph, Explorer | Complete frontend application |
| **Phase 11** | Full-stack integration, golden datasets (50–100 Qs/repo), retrieval & generation eval scripts | Integrated app + evaluation suite |
| **Phase 12** | Architecture/security/performance review, resource optimization, final docs & setup guide | Delivery-ready platform |

---

## 15. Phase 1 Completion Summary

1. **Phase status**: Complete (awaiting user review and approval).
2. **Implemented components**: Architecture specification, storage schemas, AST/symbol/graph/retrieval/agent/incremental-indexing designs, and 12-phase roadmap.
3. **Files created or modified**: `PHASE_1_ARCHITECTURE_PROPOSAL.md`.
4. **Important architectural decisions**: FastAPI + React/Vite/TS, SQLite + Qdrant local mode + code-tokenized BM25 + NetworkX (all behind clean interfaces), `py-tree-sitter` prebuilt wheels, FastEmbed ONNX for CPU embeddings/reranking, LangGraph with deterministic-first routing, and honest confidence-tagged symbol resolution.
5. **Pending work**: Phase 2 greenfield initialization (directory scaffolding, dependency manifests, config, SQLite setup, storage abstractions, logging, and base documentation).
6. **Known issues and limitations**: Ollama daemon is installed but not currently running (will only be needed when testing local LLM inference); Tree-sitter provides syntax-level parsing rather than compiler-grade type checking.
7. **Manual verification commands**: None required for Phase 1.
8. **Expected results**: Architecture alignment before writing code.
9. **Documentation updates**: `PHASE_1_ARCHITECTURE_PROPOSAL.md` created; `ARCHITECTURE.md`, `DECISIONS.md`, `PROJECT_STATUS.md`, `DEVELOPMENT.md`, and `README.md` will be initialized in Phase 2.
10. **Next phase objectives (Phase 2)**: Create the `backend/` and `frontend/` skeletons, configure dependencies, set up Pydantic settings & `.env.example`, implement SQLite schema and storage interfaces, add structured logging and centralized exception handling, and create the initial documentation suite.

---

## 16. Preferences Needed Before Phase 2

1. **Frontend framework**: **React + Vite + TypeScript + Tailwind CSS** (lighter RAM usage, clean SPA pairing with FastAPI) or **Next.js (App Router)**?
2. **Default LLM & Embedding setup**: **FastEmbed (`BAAI/bge-small-en-v1.5`) + Ollama** as the default local-first config, with Gemini / Groq / OpenRouter ready via `.env`?
3. **Access model for V1**: **Single-user local workspace** (no login screen, optional `GITHUB_TOKEN` in `.env` for private repos / higher rate limits)?
4. **Initial evaluation repositories (Phase 11)**: Start with **`requests`** (Python) and a compact **FastAPI** or **TypeScript** repository so CPU indexing stays fast?
