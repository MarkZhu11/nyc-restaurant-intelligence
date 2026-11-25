"""Render the final mentor summary Markdown to PDF with headless Chrome.

The Markdown file is the editable source. Run after editing it or the diagram:

    python scripts/build_architecture_diagram.py
    python scripts/build_final_summary_pdf.py

Requires the `markdown` package and Google Chrome or Chromium on PATH
(override with CHROME=/path/to/chrome).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import markdown

SOURCE = Path("reports/Gateway_Solutions_NYC_Restaurant_Intelligence_Final_Summary.md")
OUTPUT = SOURCE.with_suffix(".pdf")

CSS = """
@page { size: Letter; margin: 15mm 15mm 16mm 15mm;
  @bottom-left { content: "NYC Restaurant Intelligence Platform · Final summary · 25 Nov 2026";
    font: 7.5pt Inter, sans-serif; color: #8792A2; }
  @bottom-right { content: counter(page); font: 7.5pt Inter, sans-serif; color: #8792A2; } }
@page cover { @bottom-left { content: none; } @bottom-right { content: none; } }
@page landscape { size: Letter landscape; margin: 8mm 8mm 10mm 8mm; }
:root { --navy: #1F3A5F; --ink: #1E2733; --muted: #5B6B82; --line: #DDE3EA; }
html { font-family: Inter, "DejaVu Sans", Arial, sans-serif; color: var(--ink);
  font-size: 9pt; line-height: 1.42; }
body { margin: 0; }
h1 { color: var(--navy); font-size: 25pt; line-height: 1.15; margin: 0 0 10pt; }
h2 { color: var(--navy); font-size: 15pt; margin: 0 0 8pt; padding-bottom: 4pt;
  border-bottom: 2px solid var(--navy); break-after: avoid; }
h3 { color: var(--navy); font-size: 11pt; margin: 12pt 0 5pt; break-after: avoid; }
p, li { margin: 0 0 6pt; }
ul, ol { padding-left: 16pt; margin: 0 0 8pt; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 7.6pt; background: #F1F4F8;
  padding: 0 2pt; border-radius: 2pt; }
table { width: 100%; border-collapse: collapse; margin: 4pt 0 10pt; font-size: 7.6pt;
  line-height: 1.32; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th { background: var(--navy); color: #fff; text-align: left; font-weight: 600;
  padding: 4pt 5pt; }
td { border-bottom: 1px solid var(--line); padding: 3.5pt 5pt; vertical-align: top; }
tbody tr:nth-child(even) td { background: #F8FAFC; }
.s { display: inline-block; white-space: nowrap; font-size: 6.8pt; font-weight: 600;
  padding: 0.5pt 4pt; border-radius: 3pt; border: 1px solid; }
.s.ok { color: #1F3A5F; border-color: #1F3A5F; background: #EEF3F9; }
.s.pr { color: #8A5A0B; border-color: #B7791F; background: #FFF6E2; }
.s.pa { color: #8A5A0B; border-color: #B7791F; background: #FFFBF0; border-style: dashed; }
.s.ev { color: #4B5563; border-color: #9AA3AF; background: #F4F4F5; }
.s.pl { color: #4B5563; border-color: #9AA3AF; background: #FFFFFF; border-style: dotted; }
.page-break { break-after: page; height: 0; }
.cover { page: cover; break-after: page; padding-top: 70pt; }
.cover-org { color: var(--muted); font-size: 10pt; letter-spacing: 0.6pt;
  text-transform: uppercase; margin-bottom: 14pt; border-left: 4px solid var(--navy);
  padding-left: 8pt; }
.cover h1 { font-size: 28pt; max-width: 90%; }
.cover-sub { font-size: 13pt; color: var(--muted); margin-bottom: 26pt; max-width: 85%; }
.cover-line { font-size: 11.5pt; line-height: 1.5; color: var(--ink); background: #F4F7FB;
  border-left: 4px solid var(--navy); padding: 10pt 14pt; margin-bottom: 30pt; }
.cover table { font-size: 9pt; }
.cover table thead { display: none; }
.cover td:first-child { width: 28%; color: var(--muted); font-weight: 600; }
.cover-note { margin-top: 26pt; font-size: 8.5pt; color: var(--muted); }
figure { margin: 6pt 0 12pt; }
figure img { width: 100%; }
figcaption { font-size: 7.8pt; color: var(--muted); margin-top: 3pt; }
.arch-page { page: landscape; break-before: page; break-after: page; }
.arch-page img { width: 100%; max-height: 190mm; object-fit: contain; display: block; }
"""


def find_chrome() -> str:
    for name in (os.environ.get("CHROME"), "google-chrome", "chromium", "chromium-browser"):
        if name and shutil.which(name):
            return shutil.which(name)  # type: ignore[return-value]
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if Path(mac).exists():
        return mac
    raise SystemExit("Chrome or Chromium not found; set CHROME=/path/to/chrome")


def render_html(source: Path) -> str:
    body = markdown.markdown(
        source.read_text(encoding="utf-8"),
        extensions=["tables", "md_in_html", "attr_list"],
    )
    base = source.resolve().parent.as_uri() + "/"
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f'<base href="{base}"><title>NYC Restaurant Intelligence: final summary</title>'
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--keep-html", action="store_true")
    args = parser.parse_args()
    html_text = render_html(args.source)
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "summary.html"
        html_path.write_text(html_text, encoding="utf-8")
        if args.keep_html:
            shutil.copy(html_path, args.output.with_suffix(".html"))
        subprocess.run(
            [
                find_chrome(),
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--allow-file-access-from-files",
                f"--print-to-pdf={args.output.resolve()}",
                html_path.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
