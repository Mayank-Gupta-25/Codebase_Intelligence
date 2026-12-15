"""Unit tests for FileFilter, .gitignore, binary/vendor rules, and language detection."""

from pathlib import Path

from app.ingestion.file_filter import (
    FileFilter,
    LanguageRegistry,
    is_binary_file,
    is_generated_file,
)


def test_file_filter_respects_gitignore_and_exclusions(tmp_path: Path) -> None:
    # Create .gitignore
    (tmp_path / ".gitignore").write_text("ignored_dir/\n*.secret.py\n", encoding="utf-8")

    # Accepted source files
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main():\n    return 1\n", encoding="utf-8")
    (tmp_path / "src" / "index.ts").write_text("export const x: number = 42;\n", encoding="utf-8")
    (tmp_path / "src" / "core.cpp").write_text(
        "int add(int a, int b) { return a + b; }\n", encoding="utf-8"
    )
    (tmp_path / "src" / "Main.java").write_text("class Main {}\n", encoding="utf-8")

    # Accepted important config & docs
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")

    # Excluded by .gitignore
    (tmp_path / "ignored_dir").mkdir()
    (tmp_path / "ignored_dir" / "skip.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "src" / "keys.secret.py").write_text("KEY = 'abc'\n", encoding="utf-8")

    # Excluded vendor/dependency & build directories
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text(
        "module.exports = {};\n", encoding="utf-8"
    )
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "out.js").write_text("console.log(1);\n", encoding="utf-8")

    # Excluded lockfile & generated artifact
    (tmp_path / "package-lock.json").write_text('{"lockfileVersion": 3}\n', encoding="utf-8")
    (tmp_path / "src" / "bundle.min.js").write_text("function a(){}\n", encoding="utf-8")

    # Excluded binary file (null bytes inside .py extension)
    (tmp_path / "src" / "corrupt.py").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00IHDR")

    # Excluded duplicate content
    (tmp_path / "src" / "app_copy.py").write_text("def main():\n    return 1\n", encoding="utf-8")

    # Excluded oversized file (> 1 KB when configured with max_file_size_kb=1)
    (tmp_path / "src" / "huge.py").write_text("x = 1\n" * 400, encoding="utf-8")

    file_filter = FileFilter(max_file_size_kb=1, max_files_per_repo=100, deduplicate_content=True)
    result = file_filter.discover_files(tmp_path)

    accepted_paths = {f.relative_path for f in result.accepted}
    assert accepted_paths == {
        "README.md",
        "pyproject.toml",
        "src/Main.java",
        "src/app.py",
        "src/core.cpp",
        "src/index.ts",
    }

    by_path = {f.relative_path: f for f in result.accepted}
    assert by_path["src/app.py"].language == "python"
    assert by_path["src/app.py"].is_config_or_doc is False
    assert by_path["src/app.py"].line_count == 2
    assert by_path["src/index.ts"].language == "typescript"
    assert by_path["src/core.cpp"].language == "cpp"
    assert by_path["src/Main.java"].language == "java"
    assert by_path["pyproject.toml"].is_config_or_doc is True
    assert by_path["README.md"].is_config_or_doc is True

    assert result.skipped_counts.get("gitignore", 0) >= 2
    assert result.skipped_counts.get("excluded_dir", 0) >= 2
    assert result.skipped_counts.get("lockfile", 0) == 1
    assert result.skipped_counts.get("generated", 0) == 1
    assert result.skipped_counts.get("binary", 0) == 1
    assert result.skipped_counts.get("duplicate_content", 0) == 1
    assert result.skipped_counts.get("too_large", 0) == 1


def test_language_registry_and_helpers(tmp_path: Path) -> None:
    registry = LanguageRegistry()
    registry.register_extension(".rs", "rust")
    assert registry.detect_language("src/lib.rs") == ("rust", False)
    assert registry.detect_language("Dockerfile") == ("dockerfile", True)
    assert registry.detect_language("notes.unknownext") == (None, False)

    assert is_generated_file("app/proto_pb2.py") is True
    assert is_generated_file("app/service.py") is False

    bin_file = tmp_path / "sample.bin"
    bin_file.write_bytes(b"\x00\x01\x02")
    assert is_binary_file(bin_file) is True
