"""Abstract storage interfaces and typed domain records.

All persistence layers (SQLite, Qdrant, BM25, NetworkX) sit behind these
interfaces so backends can be swapped (e.g., NetworkX -> Neo4j, local Qdrant ->
remote Qdrant) without modifying indexing, retrieval, or agent code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class RepositoryRecord:
    id: str
    name: str
    url: str
    default_branch: str
    selected_branch: str
    local_path: str | None = None
    last_indexed_commit_sha: str | None = None
    status: str = "connected"
    embedding_model: str | None = None
    embedding_dim: int | None = None
    file_count: int = 0
    symbol_count: int = 0
    edge_count: int = 0
    created_at: str | None = None
    updated_at: str | None = None


@dataclass(slots=True)
class IndexingJobRecord:
    id: str
    repo_id: str
    mode: str  # "full" | "incremental"
    status: str = "queued"  # queued | running | completed | failed
    stage: str = "initializing"
    progress_pct: float = 0.0
    files_processed: int = 0
    files_total: int = 0
    commit_sha: str | None = None
    error_message: str | None = None
    started_at: str | None = None
    completed_at: str | None = None


@dataclass(slots=True)
class FileRecord:
    id: str
    repo_id: str
    path: str
    language: str
    size_bytes: int
    line_count: int
    content_hash: str
    is_config_or_doc: bool = False
    updated_at: str | None = None


@dataclass(slots=True)
class SymbolRecord:
    id: str
    repo_id: str
    file_id: str
    name: str
    qualified_name: str
    symbol_type: str  # module | class | function | method | interface | type | variable
    start_line: int
    end_line: int
    start_byte: int
    end_byte: int
    parent_symbol_id: str | None = None
    signature: str | None = None
    docstring: str | None = None


@dataclass(slots=True)
class ChunkRecord:
    id: str
    repo_id: str
    file_id: str
    chunk_type: str
    content: str
    content_hash: str
    start_line: int
    end_line: int
    start_byte: int
    end_byte: int
    symbol_id: str | None = None
    parent_chunk_id: str | None = None
    context_header: str | None = None
    imports: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    token_estimate: int = 0


@dataclass(slots=True)
class SymbolRelationRecord:
    id: str
    repo_id: str
    source_symbol_id: str
    relation_type: str  # IMPORTS | CALLS | INHERITS | REFERENCES | DEFINES | CONTAINS
    resolution_status: str  # static | heuristic | unresolved
    confidence: float
    source_file_id: str
    target_symbol_id: str | None = None
    target_raw_name: str | None = None
    line_number: int | None = None


@dataclass(slots=True)
class VectorSearchResult:
    chunk_id: str
    score: float
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class LexicalSearchResult:
    chunk_id: str
    score: float
    matched_terms: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GraphNode:
    id: str
    node_type: str
    label: str
    file_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class GraphEdge:
    source: str
    target: str
    edge_type: str
    resolution_status: str = "static"
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ChatSessionRecord:
    id: str
    repo_id: str
    title: str
    created_at: str | None = None
    updated_at: str | None = None


@dataclass(slots=True)
class ChatMessageRecord:
    id: str
    session_id: str
    role: str  # "user" | "assistant"
    content: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    trace: dict[str, Any] = field(default_factory=dict)
    created_at: str | None = None


class MetadataStore(ABC):
    """Interface for relational application and source-code metadata persistence."""

    @abstractmethod
    def initialize(self) -> None:
        """Create schema tables and indexes if they do not exist."""

    @abstractmethod
    def health_check(self) -> bool:
        """Return True if the metadata store is reachable and healthy."""

    @abstractmethod
    def create_repository(self, repo: RepositoryRecord) -> RepositoryRecord:
        """Persist a new repository record."""

    @abstractmethod
    def get_repository(self, repo_id: str) -> RepositoryRecord | None:
        """Fetch a repository by ID."""

    @abstractmethod
    def get_repository_by_url(self, url: str) -> RepositoryRecord | None:
        """Fetch a repository by normalized URL."""

    @abstractmethod
    def list_repositories(self) -> list[RepositoryRecord]:
        """List all connected repositories."""

    @abstractmethod
    def update_repository(self, repo_id: str, **fields: Any) -> RepositoryRecord | None:
        """Update selected repository attributes."""

    @abstractmethod
    def delete_repository(self, repo_id: str) -> bool:
        """Delete a repository and cascade its indexed metadata."""

    @abstractmethod
    def create_indexing_job(self, job: IndexingJobRecord) -> IndexingJobRecord:
        """Create a new indexing job entry."""

    @abstractmethod
    def update_indexing_job(self, job_id: str, **fields: Any) -> IndexingJobRecord | None:
        """Update status, stage, or progress of an indexing job."""

    @abstractmethod
    def get_latest_indexing_job(self, repo_id: str) -> IndexingJobRecord | None:
        """Return the most recent indexing job for a repository."""


class VectorStore(ABC):
    """Interface for dense vector indexing and semantic similarity search."""

    @abstractmethod
    def ensure_collection(self, repo_id: str, vector_dim: int, model_id: str) -> None:
        """Ensure vector collection exists with matching dimension and model metadata."""

    @abstractmethod
    def upsert_vectors(
        self,
        repo_id: str,
        chunk_ids: list[str],
        vectors: list[list[float]],
        payloads: list[dict[str, Any]],
    ) -> None:
        """Insert or update chunk vectors."""

    @abstractmethod
    def delete_by_chunk_ids(self, repo_id: str, chunk_ids: list[str]) -> None:
        """Remove vectors for deleted or superseded chunks."""

    @abstractmethod
    def delete_repository(self, repo_id: str) -> None:
        """Drop all vectors belonging to a repository."""

    @abstractmethod
    def search(
        self,
        repo_id: str,
        query_vector: list[float],
        limit: int = 20,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorSearchResult]:
        """Run dense nearest-neighbor search with optional metadata filters."""


class LexicalStore(ABC):
    """Interface for BM25 and code-identifier lexical search."""

    @abstractmethod
    def build_index(self, repo_id: str, documents: dict[str, str]) -> None:
        """Build and persist the lexical index for a repository."""

    @abstractmethod
    def search(
        self,
        repo_id: str,
        query: str,
        limit: int = 20,
    ) -> list[LexicalSearchResult]:
        """Search indexed chunks by lexical relevance."""

    @abstractmethod
    def delete_repository(self, repo_id: str) -> None:
        """Remove persisted lexical index for a repository."""


class GraphStore(ABC):
    """Interface for code dependency and function call graph persistence & traversal."""

    @abstractmethod
    def save_graph(self, repo_id: str, nodes: list[GraphNode], edges: list[GraphEdge]) -> None:
        """Persist nodes and typed directed edges for a repository."""

    @abstractmethod
    def get_neighbors(
        self,
        repo_id: str,
        node_id: str,
        direction: str = "out",
        edge_types: list[str] | None = None,
        max_depth: int = 1,
        max_nodes: int = 40,
    ) -> tuple[list[GraphNode], list[GraphEdge]]:
        """Return bounded subgraph neighborhood around a node."""

    @abstractmethod
    def delete_repository(self, repo_id: str) -> None:
        """Remove persisted graph data for a repository."""
