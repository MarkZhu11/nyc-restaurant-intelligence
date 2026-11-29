from __future__ import annotations

import json
from pathlib import Path

from src.build_assistant_corpus import (
    DEFAULT_OUTPUT,
    MAX_CHUNK_CHARS,
    SOURCE_DOCS,
    build_corpus,
    chunk_markdown,
    render,
)


def test_committed_corpus_matches_the_source_docs() -> None:
    expected = render(build_corpus())
    assert DEFAULT_OUTPUT.read_text(encoding="utf-8") == expected, (
        "Run `python -m src.build_assistant_corpus` after editing the assistant source docs."
    )


def test_corpus_covers_guidelines_kpis_and_methodology() -> None:
    corpus = json.loads(DEFAULT_OUTPUT.read_text(encoding="utf-8"))
    paths = {chunk["path"] for chunk in corpus["chunks"]}
    assert paths == set(SOURCE_DOCS)
    assert "docs/reference/inspection_grading_guide.md" in paths
    assert "docs/reference/kpi_glossary.md" in paths
    ids = [chunk["id"] for chunk in corpus["chunks"]]
    assert len(ids) == len(set(ids))
    assert all(len(chunk["text"]) <= MAX_CHUNK_CHARS for chunk in corpus["chunks"])
    grading = next(
        chunk for chunk in corpus["chunks"] if chunk["heading"] == "Points and letter grades"
    )
    assert "0–13 points" in grading["text"] and "28 or more" in grading["text"]


def test_chunking_keeps_heading_path_and_ignores_headings_in_code() -> None:
    text = "\n".join(
        [
            "# Guide",
            "intro",
            "## Scores",
            "lower is better",
            "### Grades",
            "A B C",
            "```",
            "# not a heading",
            "```",
            "## Closures",
            "closed",
        ]
    )
    chunks = chunk_markdown("docs/x.md", text)
    assert [chunk["heading"] for chunk in chunks] == [
        "Guide",
        "Scores",
        "Scores › Grades",
        "Closures",
    ]
    assert all(chunk["title"] == "Guide" for chunk in chunks)
    assert "# not a heading" in chunks[2]["text"]
    assert chunks[1]["id"] == "docs/x.md#scores"


def test_long_sections_split_on_paragraphs(tmp_path: Path) -> None:
    paragraph = "word " * 200
    doc = tmp_path / "docs" / "long.md"
    doc.parent.mkdir()
    doc.write_text("# Long\n\n## Part\n\n" + "\n\n".join([paragraph] * 4), encoding="utf-8")
    corpus = build_corpus(tmp_path, ("docs/long.md",))
    parts = [chunk for chunk in corpus["chunks"] if chunk["heading"] == "Part"]
    assert len(parts) >= 3
    assert parts[1]["id"] == "docs/long.md#part-2"
