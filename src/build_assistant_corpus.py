"""Build the analytics assistant's document corpus from the methodology docs.

The Edge Function bundles the output (``supabase/functions/analytics-assistant/corpus.json``)
and searches it with BM25, so retrieval needs no embedding model or external service. Re-run
after editing any source document; ``tests/test_assistant_corpus.py`` fails when the committed
corpus is stale.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "supabase" / "functions" / "analytics-assistant" / "corpus.json"
CORPUS_VERSION = 1
MAX_CHUNK_CHARS = 1400

# Order matters only for tie-breaking; guidelines and KPI definitions come first.
SOURCE_DOCS = (
    "docs/reference/inspection_grading_guide.md",
    "docs/reference/kpi_glossary.md",
    "docs/risk_score_methodology.md",
    "docs/inspection_risk_analyzer.md",
    "docs/data_semantics.md",
    "docs/data_dictionary.md",
    "docs/restaurant_comparison_tool.md",
    "docs/neighborhood_triage_and_311.md",
    "docs/outdoor_dining_opportunity.md",
    "docs/neighborhood_opportunity.md",
)

HEADING = re.compile(r"^(#{1,4})\s+(.*\S)\s*$")


def _slug(text: str) -> str:
    slug = re.sub(r"[^\w]+", "-", text.lower(), flags=re.UNICODE).strip("-")
    return slug[:60] or "section"


def _split_body(body: str) -> list[str]:
    """Split a section into chunks of at most MAX_CHUNK_CHARS on paragraph boundaries."""

    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        while len(paragraph) > MAX_CHUNK_CHARS:
            if current:
                chunks.append(current)
                current = ""
            cut = paragraph.rfind("\n", 0, MAX_CHUNK_CHARS)
            cut = cut if cut > MAX_CHUNK_CHARS // 2 else MAX_CHUNK_CHARS
            chunks.append(paragraph[:cut].rstrip())
            paragraph = paragraph[cut:].lstrip()
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) > MAX_CHUNK_CHARS and current:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def chunk_markdown(path: str, text: str) -> list[dict[str, str]]:
    """Return one or more chunks per heading section of a markdown document."""

    title = Path(path).stem.replace("_", " ")
    stack: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    lines: list[str] = []
    in_fence = False

    def flush() -> None:
        body = "\n".join(lines).strip()
        if body:
            sections.append((" › ".join(stack) or title, [body]))
        lines.clear()

    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
        match = None if in_fence else HEADING.match(line)
        if not match:
            lines.append(line)
            continue
        flush()
        level = len(match.group(1))
        heading = match.group(2).strip()
        if level == 1:
            title = heading
            stack = []
            continue
        del stack[level - 2 :]
        stack.append(heading)
    flush()

    chunks: list[dict[str, str]] = []
    seen: dict[str, int] = {}
    for heading, (body,) in sections:
        for part in _split_body(body):
            base = f"{path}#{_slug(heading)}"
            seen[base] = seen.get(base, 0) + 1
            chunk_id = base if seen[base] == 1 else f"{base}-{seen[base]}"
            chunks.append(
                {"id": chunk_id, "path": path, "title": title, "heading": heading, "text": part}
            )
    return chunks


def build_corpus(root: Path = ROOT, sources: tuple[str, ...] = SOURCE_DOCS) -> dict[str, object]:
    chunks: list[dict[str, str]] = []
    for source in sources:
        chunks.extend(chunk_markdown(source, (root / source).read_text(encoding="utf-8")))
    return {"version": CORPUS_VERSION, "sources": list(sources), "chunks": chunks}


def render(corpus: dict[str, object]) -> str:
    return json.dumps(corpus, ensure_ascii=False, indent=1) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    corpus = build_corpus()
    args.output.write_text(render(corpus), encoding="utf-8")
    print(json.dumps({"output": str(args.output), "chunks": len(corpus["chunks"])}))


if __name__ == "__main__":
    main()
