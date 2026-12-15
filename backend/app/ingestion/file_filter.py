"""Intelligent repository file discovery, filtering, deduplication, and language detection."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

import pathspec

from app.core.security import normalize_posix_path, safe_resolve_path

# Primary AST-supported source code languages (Phase 4) + common config/doc languages
DEFAULT_LANGUAGE_BY_EXTENSION: dict[str, str] = {
    # Priority AST languages
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",
    ".java": "java",
    # Config, manifest, script, and documentation files
    ".md": "markdown",
    ".rst": "rst",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".cfg": "ini",
    ".sh": "shell",
    ".bash": "shell",
    ".sql": "sql",
    ".xml": "xml",
    ".gradle": "gradle",
}

DEFAULT_LANGUAGE_BY_FILENAME: dict[str, str] = {
    "dockerfile": "dockerfile",
    "makefile": "makefile",
    "cmakelists.txt": "cmake",
    "requirements.txt": "requirements",
    "requirements-dev.txt": "requirements",
    "pyproject.toml": "toml",
    "package.json": "json",
    "tsconfig.json": "json",
    "pom.xml": "xml",
    "build.gradle": "gradle",
    "docker-compose.yml": "yaml",
    "docker-compose.yaml": "yaml",
}

CONFIG_AND_DOC_LANGUAGES: frozenset[str] = frozenset(
    {
        "markdown",
        "rst",
        "json",
        "yaml",
        "toml",
        "ini",
        "dockerfile",
        "makefile",
        "cmake",
        "requirements",
        "xml",
        "gradle",
    }
)

EXCLUDED_DIRECTORIES: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        "site-packages",
        "vendor",
        "third_party",
        "bower_components",
        "dist",
        "build",
        "out",
        "target",
        ".next",
        ".nuxt",
        ".svelte-kit",
        "coverage",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".eggs",
        ".gradle",
        ".idea",
        ".vscode",
        "bin",
        "obj",
    }
)

EXCLUDED_LOCKFILES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "pipfile.lock",
        "cargo.lock",
        "gemfile.lock",
        "composer.lock",
        "go.sum",
        "uv.lock",
        "bun.lockb",
    }
)

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".ico",
        ".webp",
        ".svgz",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".o",
        ".obj",
        ".a",
        ".lib",
        ".class",
        ".jar",
        ".war",
        ".pyc",
        ".pyo",
        ".pyd",
        ".whl",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".otf",
        ".mp3",
        ".mp4",
        ".wav",
        ".avi",
        ".mov",
        ".sqlite",
        ".db",
        ".bin",
        ".dat",
        ".wasm",
    }
)

GENERATED_SUFFIXES: tuple[str, ...] = (
    ".min.js",
    ".min.css",
    ".bundle.js",
    ".map",
    "_pb2.py",
    "_pb2_grpc.py",
    ".pb.go",
    ".generated.ts",
    ".generated.js",
    ".d.ts.map",
)


@dataclass(slots=True)
class DiscoveredFile:
    relative_path: str
    absolute_path: Path
    language: str
    size_bytes: int
    line_count: int
    content_hash: str
    is_config_or_doc: bool


@dataclass(slots=True)
class FileDiscoveryResult:
    accepted: list[DiscoveredFile] = field(default_factory=list)
    skipped_counts: dict[str, int] = field(default_factory=dict)

    def record_skip(self, reason: str) -> None:
        self.skipped_counts[reason] = self.skipped_counts.get(reason, 0) + 1


class LanguageRegistry:
    """Configurable mapping from file paths to normalized language names."""

    def __init__(
        self,
        extensions: dict[str, str] | None = None,
        filenames: dict[str, str] | None = None,
    ) -> None:
        self._extensions = dict(extensions or DEFAULT_LANGUAGE_BY_EXTENSION)
        self._filenames = {
            k.lower(): v for k, v in (filenames or DEFAULT_LANGUAGE_BY_FILENAME).items()
        }

    def register_extension(self, ext: str, language: str) -> None:
        normalized = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
        self._extensions[normalized] = language

    def detect_language(self, relative_path: str) -> tuple[str | None, bool]:
        """Return (language, is_config_or_doc) or (None, False) if unsupported."""
        filename = Path(relative_path).name.lower()
        if filename in self._filenames:
            lang = self._filenames[filename]
            return lang, lang in CONFIG_AND_DOC_LANGUAGES

        ext = Path(relative_path).suffix.lower()
        if ext in self._extensions:
            lang = self._extensions[ext]
            return lang, lang in CONFIG_AND_DOC_LANGUAGES

        return None, False


def is_binary_file(file_path: Path, sample_size: int = 8192) -> bool:
    """Detect binary files via extension and null-byte/UTF-8 content sniffing."""
    if file_path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with file_path.open("rb") as handle:
            chunk = handle.read(sample_size)
    except OSError:
        return True

    if not chunk:
        return False
    if b"\x00" in chunk:
        return True
    try:
        chunk.decode("utf-8")
    except UnicodeDecodeError:
        # Allow latin-1 text only if printable ratio is high; otherwise treat as binary
        non_text = sum(1 for byte in chunk if byte < 9 or (13 < byte < 32))
        if non_text / len(chunk) > 0.15:
            return True
    return False


def is_generated_file(relative_path: str) -> bool:
    """Return True if the filename matches common generated/minified artifact patterns."""
    lowered = relative_path.lower()
    return any(lowered.endswith(suffix) for suffix in GENERATED_SUFFIXES)


def _load_gitignore_spec(directory: Path) -> pathspec.PathSpec | None:
    gitignore_path = directory / ".gitignore"
    if not gitignore_path.is_file():
        return None
    try:
        lines = gitignore_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return pathspec.PathSpec.from_lines("gitwildmatch", lines)
    except OSError:
        return None


class FileFilter:
    """Walks a repository root and selects clean, non-duplicate source & config files."""

    def __init__(
        self,
        max_file_size_kb: int = 512,
        max_files_per_repo: int = 5000,
        deduplicate_content: bool = True,
        language_registry: LanguageRegistry | None = None,
        extra_excluded_dirs: set[str] | None = None,
    ) -> None:
        self.max_file_size_bytes = max_file_size_kb * 1024
        self.max_files_per_repo = max_files_per_repo
        self.deduplicate_content = deduplicate_content
        self.language_registry = language_registry or LanguageRegistry()
        self.excluded_dirs = set(EXCLUDED_DIRECTORIES) | (extra_excluded_dirs or set())

    def discover_files(self, repo_root: Path) -> FileDiscoveryResult:
        """Discover and filter indexable files under repo_root."""
        root_resolved = repo_root.resolve()
        result = FileDiscoveryResult()
        seen_hashes: set[str] = set()

        # Map directory path -> list of (base_dir, PathSpec) active in that subtree
        active_specs: dict[Path, list[tuple[Path, pathspec.PathSpec]]] = {}
        root_spec = _load_gitignore_spec(root_resolved)
        active_specs[root_resolved] = [(root_resolved, root_spec)] if root_spec else []

        for dirpath_str, dirnames, filenames in os.walk(root_resolved, topdown=True):
            current_dir = Path(dirpath_str)
            specs = list(active_specs.get(current_dir, []))

            if current_dir != root_resolved:
                local_spec = _load_gitignore_spec(current_dir)
                if local_spec:
                    specs.append((current_dir, local_spec))

            # Prune excluded and gitignored directories in-place
            kept_dirs: list[str] = []
            for dirname in sorted(dirnames):
                if dirname in self.excluded_dirs or dirname.endswith(".egg-info"):
                    result.record_skip("excluded_dir")
                    continue
                subdir = current_dir / dirname
                if self._matches_gitignore(subdir, specs, is_dir=True):
                    result.record_skip("gitignore")
                    continue
                kept_dirs.append(dirname)
                active_specs[subdir] = specs
            dirnames[:] = kept_dirs

            for filename in sorted(filenames):
                if len(result.accepted) >= self.max_files_per_repo:
                    result.record_skip("max_files_reached")
                    continue

                file_path = current_dir / filename
                if file_path.is_symlink():
                    result.record_skip("symlink")
                    continue

                rel_posix = normalize_posix_path(file_path.relative_to(root_resolved))
                safe_path = safe_resolve_path(root_resolved, rel_posix)

                if filename.lower() in EXCLUDED_LOCKFILES:
                    result.record_skip("lockfile")
                    continue

                if is_generated_file(rel_posix):
                    result.record_skip("generated")
                    continue

                if self._matches_gitignore(safe_path, specs, is_dir=False):
                    result.record_skip("gitignore")
                    continue

                language, is_config_or_doc = self.language_registry.detect_language(rel_posix)
                if language is None:
                    result.record_skip("unsupported_language")
                    continue

                try:
                    size_bytes = safe_path.stat().st_size
                except OSError:
                    result.record_skip("unreadable")
                    continue

                if size_bytes == 0:
                    result.record_skip("empty")
                    continue

                if size_bytes > self.max_file_size_bytes:
                    result.record_skip("too_large")
                    continue

                if is_binary_file(safe_path):
                    result.record_skip("binary")
                    continue

                try:
                    raw_bytes = safe_path.read_bytes()
                except OSError:
                    result.record_skip("unreadable")
                    continue

                content_hash = hashlib.sha256(raw_bytes).hexdigest()
                if self.deduplicate_content and content_hash in seen_hashes:
                    result.record_skip("duplicate_content")
                    continue
                seen_hashes.add(content_hash)

                has_trailing_partial = 1 if (raw_bytes and not raw_bytes.endswith(b"\n")) else 0
                line_count = raw_bytes.count(b"\n") + has_trailing_partial
                result.accepted.append(
                    DiscoveredFile(
                        relative_path=rel_posix,
                        absolute_path=safe_path,
                        language=language,
                        size_bytes=size_bytes,
                        line_count=line_count,
                        content_hash=content_hash,
                        is_config_or_doc=is_config_or_doc,
                    )
                )

        return result

    @staticmethod
    def _matches_gitignore(
        target: Path,
        specs: list[tuple[Path, pathspec.PathSpec]],
        is_dir: bool,
    ) -> bool:
        for base_dir, spec in specs:
            try:
                rel = normalize_posix_path(target.relative_to(base_dir))
            except ValueError:
                continue
            candidate = f"{rel}/" if is_dir else rel
            if spec.match_file(candidate) or spec.match_file(rel):
                return True
        return False
