"""Build the master architecture diagram as Draw.io, SVG and PNG from one spec.

The spec below is the single source of truth. Edit it, then run:

    python scripts/build_architecture_diagram.py

Outputs (docs/architecture/):
- nyc_restaurant_intelligence_master_architecture.drawio  (two pages: overview + master)
- nyc_restaurant_intelligence_master_architecture.svg
- nyc_restaurant_intelligence_master_architecture.png      (2x, needs cairosvg)
- nyc_restaurant_intelligence_architecture_overview.svg / .png

Status of each box reflects the repository state on 2026-11-25 (main at 46eea93).
"""

from __future__ import annotations

import argparse
import html
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

OUT_DIR = Path("docs/architecture")
STEM = "nyc_restaurant_intelligence_master_architecture"
OVERVIEW_STEM = "nyc_restaurant_intelligence_architecture_overview"
FONT = "Inter, 'DejaVu Sans', Arial, sans-serif"

NAVY = "#1F3A5F"
INK = "#1E2733"
MUTED = "#5B6B82"

STATUS_STYLE = {
    # status: (fill, stroke, dash, text colour, legend label)
    "active": ("#F4F7FB", NAVY, "", INK, "Active / verified"),
    "security": ("#EFF7F2", "#2F6F4F", "", INK, "Security control"),
    "partial": ("#FFF9EC", "#B7791F", "6 4", INK, "Prototype / partial"),
    "planned": ("#F4F4F5", "#9AA3AF", "2 3", "#4B5563", "Planned / evaluated / not merged"),
    "failing": ("#FDF1F1", "#B23B3B", "6 4", INK, "Configured but failing"),
}

COLUMN_W = 290
COLUMN_GAP = 40
MARGIN = 40
TITLE_H = 92
LANE_HEADER_H = 40
BOX_GAP = 12
GROUP_LABEL_H = 22
TITLE_PX = 12.5
BODY_PX = 11
LINE_H = 15
PAD = 9
TITLE_WRAP = 36
BODY_WRAP = 46


@dataclass
class Box:
    key: str
    title: str
    lines: list[str]
    status: str = "active"
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0
    wrapped_title: list[str] = field(default_factory=list)
    wrapped_lines: list[str] = field(default_factory=list)


# Column title, then a list of items: ("group", label) or Box.
COLUMNS: list[tuple[str, list]] = [
    (
        "1  External sources",
        [
            ("group", "Public datasets"),
            Box(
                "A1",
                "NYC DOHMH Restaurant Inspections",
                [
                    "NYC Open Data 43nn-pn8j, full CSV export",
                    "Core source: restaurants, inspections, violations",
                    "Snapshot 2026-11-04: 294,707 rows",
                ],
            ),
            Box(
                "A2",
                "NTA 2020 boundaries + tract-to-NTA crosswalk",
                ["NYC Open Data 9nt8-h7nd and hm78-6dwm", "262 NTAs, 2,327 census tracts"],
            ),
            Box(
                "A3",
                "ACS 2024 5-year estimates",
                ["US Census API (key required)", "Tract estimates with margins of error"],
            ),
            Box(
                "A4",
                "Dining Out NYC licenses",
                ["NYC Open Data fpeh-f7ci, 2,539 rows", "Supply activity and outdoor dining"],
            ),
            Box(
                "A5",
                "NYC 311 food complaints",
                [
                    "erm2-nwe9: Food Establishment, Food Poisoning",
                    "85,707 rows, 2021-01 to 2026-11",
                    "Context only, not used in any score",
                ],
            ),
            ("group", "Non-dataset evidence"),
            Box(
                "A6",
                "General RSS discovery frame (5 feeds)",
                [
                    "Eater NY, Gothamist, What Now New York,",
                    "Secret NYC, QSR Magazine",
                    "Not bound to any topic or query",
                ],
            ),
            Box(
                "A7",
                "Topic RSS monitoring frame (6 feeds)",
                [
                    "Google News RSS x3, Secret NYC search x3",
                    "Matcha cafes, Omakase, Korean fried chicken",
                ],
            ),
            Box(
                "A8",
                "Historical general frame",
                [
                    "Google News RSS, 2 fixed general queries",
                    "12-week backfill 2026-08-24 to 2026-11-15",
                    "Not comparable with the live frame",
                ],
                "partial",
            ),
            Box(
                "A9",
                "Official menu pages (4)",
                ["Matcha spike only, one snapshot", "No menu adoption history"],
                "partial",
            ),
            ("group", "Evaluated, disabled or not merged"),
            Box(
                "A10",
                "Evaluated, not active",
                [
                    "GDELT: stopped, 0.5 completeness",
                    "Google Trends: no API access yet",
                    "What Now search RSS: HTTP 429",
                    "Open-source LLM endpoint: not configured",
                ],
                "planned",
            ),
            Box(
                "A11",
                "Open PR #5 (not merged)",
                [
                    "NYS liquor licenses, NYS taxable sales,",
                    "City Record, Federal Register, Legistar",
                ],
                "planned",
            ),
        ],
    ),
    (
        "2  Ingestion and extraction",
        [
            Box(
                "B1",
                "Immutable snapshot extract",
                [
                    "src/extract.py: retries, SHA-256, metadata",
                    "Built in a hidden .incomplete folder,",
                    "then published atomically, never overwritten",
                ],
            ),
            Box(
                "B2",
                "API sampling and raw profile",
                ["sample_api.py, profile.py", "27-column source contract, fail-closed"],
            ),
            Box(
                "B3",
                "Enrichment extract",
                [
                    "src/enrichment.py --extract",
                    "NTA polygons, crosswalk, ACS, Dining Out",
                    "Versioned bundle with manifest hashes",
                ],
            ),
            Box(
                "B4",
                "311 complaints extract",
                ["src/complaints_311.py --extract", "Row count checked before and after paging"],
            ),
            Box(
                "B5",
                "Discovery ingestion",
                [
                    "discovery_ingestion.py,",
                    "candidate_weekly_metrics.py --extract",
                    "Per-source status, sampling completeness,",
                    "sampling-frame ID and hash",
                ],
            ),
            Box(
                "B6",
                "Weekly monitoring extract",
                ["weekly_market_trends.py --extract", "Completed Monday-Sunday week only"],
            ),
            Box(
                "B7",
                "History backfill and attention spike",
                ["discovery_history_backfill.py", "attention_signals.py (RSS + menu pages)"],
                "partial",
            ),
        ],
    ),
    (
        "3  Validation and entity resolution",
        [
            Box(
                "C1",
                "Transform",
                [
                    "Typed staging to 3 clean Parquet tables",
                    "Quality issues, quarantine, row lineage",
                    "Raw-to-clean reconciliation gate",
                ],
            ),
            Box(
                "C2",
                "Transactional load and validation",
                [
                    "load.py: manifest gate, one DuckDB",
                    "transaction, idempotent rerun",
                    "validate.py: 37/37 independent checks",
                    "Lineage reviewed for 6 real restaurants",
                ],
            ),
            Box(
                "C3",
                "Keys and identity rules",
                [
                    "CAMIS kept as string (ADR 0001)",
                    "Inspection key: CAMIS + date + type",
                    "1900-01-01 means not yet inspected",
                ],
            ),
            Box(
                "C4",
                "Geographic and entity matching",
                [
                    "Point-in-polygon to NTA: 99.96% matched",
                    "Dining Out: auto_accepted / needs_review",
                    "311: exact address or single-CAMIS BBL,",
                    "69.9% matched; food halls left unmatched",
                ],
            ),
            Box(
                "C5",
                "Document and event deduplication",
                [
                    "Canonical URL + content hash + exact title",
                    "TF-IDF / character-trigram candidates",
                    "Event clusters: type, date, trigram, entity",
                ],
            ),
            Box(
                "C6",
                "Candidate extraction and normalization",
                [
                    "Taxonomy aliases, 6 candidate types",
                    "Unknown n-grams need 2+ deduped documents",
                    "Rules only; optional LLM path is off",
                ],
            ),
        ],
    ),
    (
        "4  Storage and database layers",
        [
            ("group", "Local (owner's machine)"),
            Box(
                "D1",
                "Immutable files",
                [
                    "data/raw: CSV + snapshot metadata",
                    "data/staging: Parquet + manifests",
                    "data/enrichment, data/discovery bundles",
                ],
            ),
            Box(
                "D2",
                "Local DuckDB and reports",
                [
                    "nyc_restaurant_inspections.duckdb",
                    "market_trends.duckdb",
                    "reports/*.json evidence artifacts",
                ],
            ),
            ("group", "Publishers"),
            Box(
                "D3",
                "Idempotent publishers",
                [
                    "publish_supabase, publish_enrichment,",
                    "publish_complaints_311, publish_*_trends",
                    "One transaction, COPY, commit marker;",
                    "same artifact again = verify only",
                ],
            ),
            ("group", "Supabase PostgreSQL"),
            Box(
                "D4",
                "Core and enrichment tables (RLS on)",
                [
                    "restaurants, inspections, violations",
                    "ref_nta2020, fact_acs_tract, dining_out_*",
                    "mart_nta_restaurant_kpi, loaded_* markers",
                ],
            ),
            Box(
                "D5",
                "Serving marts",
                [
                    "mart_restaurant_risk_current (+311)",
                    "mart_outdoor_dining_candidates",
                    "Rebuilt by refresh_serving_marts.py",
                ],
            ),
            Box(
                "D6",
                "private_market_trends schema",
                [
                    "Source documents, observations, weekly runs",
                    "Discovery candidates, metrics, evaluations",
                    "Promotion log, published cards",
                ],
            ),
            Box(
                "D7",
                "fact_outdoor_dining_compliance",
                ["Table exists but is empty", "No compliance data loaded"],
                "planned",
            ),
        ],
    ),
    (
        "5  Analytics and trend intelligence",
        [
            ("group", "Restaurant analytics (SQL views)"),
            Box(
                "E1",
                "Restaurant comparison",
                [
                    "2-4 restaurants, last 5 inspections",
                    "Repeated violations, NTA and ACS peers",
                ],
            ),
            Box(
                "E2",
                "Inspection Risk Score v2",
                [
                    "Routine avg 45, latest 25, non-A 20,",
                    "repeat codes 10 (0-100 triage index)",
                    "As-of back-test AUC 0.69, n = 14,717",
                ],
            ),
            Box(
                "E3",
                "Neighborhood triage + 311 context",
                [
                    "Risk order within each 2020 NTA",
                    "188 of 221 NTAs ranked",
                    "311 added +0.001 AUC, so not scored",
                ],
            ),
            Box(
                "E4",
                "Outdoor Dining Opportunity v1",
                [
                    "NTA penetration tier (Wilson 95% CI)",
                    "Adoption score 0-100, holdout AUC 0.80-0.82",
                    "Supply side only; compliance not assessed",
                ],
            ),
            Box(
                "E5",
                "Neighborhood Opportunity v1 (PR #7, open)",
                [
                    "Location ranking and cuisine supply gaps",
                    "Openings cluster in saturated NTAs (1.59x),",
                    "not in gap cells (0.40x)",
                ],
                "planned",
            ),
            ("group", "Market trend intelligence (Python)"),
            Box(
                "E6",
                "Two-sided Trend Card MVP",
                [
                    "Supply: all Dining Out licenses in NTA",
                    "Attention: RSS; menu: 4 pages, 1 snapshot",
                    "Demand = null, so insufficient_evidence",
                ],
                "partial",
            ),
            Box(
                "E7",
                "Weekly topic monitoring (3 topics)",
                [
                    "Rule-backed observations per week",
                    "1 live week; persistence needs 12 weeks",
                ],
                "partial",
            ),
            Box(
                "E8",
                "Discovery review queue",
                [
                    "Discovery Score ranks; evidence coverage",
                    "is separate. 2 candidates, 0 validated",
                    "Human promotion via CLI only",
                ],
                "partial",
            ),
            Box(
                "E9",
                "Decision gates",
                [
                    "Unknown demand: no opportunity claim",
                    "Thin evidence: no risk band shown",
                    "Missing components leave the denominator",
                ],
                "security",
            ),
        ],
    ),
    (
        "6  Serving, API and security boundary",
        [
            Box(
                "F1",
                "Edge Function restaurant-comparison",
                [
                    "Deno, GET only, validated inputs",
                    "search, compare, risk, profile, outdoor,",
                    "outdoor_candidates, triage, neighborhoods",
                    "Cache headers, X-Request-ID, Server-Timing",
                ],
            ),
            Box(
                "F2",
                "Service-role boundary",
                [
                    "Service-role key only in Supabase runtime",
                    "api_* views: security_invoker,",
                    "SELECT granted to service_role only",
                ],
                "security",
            ),
            Box(
                "F3",
                "Browser REST views (publishable key)",
                [
                    "market_trend_catalog / latest / history /",
                    "evidence_api, market_trend_cards_api,",
                    "trend_discovery_latest / history_api",
                    "SELECT only, published rows only",
                ],
            ),
            Box(
                "F4",
                "Row Level Security and grants",
                [
                    "RLS enabled on every table",
                    "anon / authenticated: no table grants",
                    "auto_expose_new_tables = false",
                ],
                "security",
            ),
            Box(
                "F5",
                "Static fallback and local API",
                [
                    "Manifest-validated JSON in the bundle",
                    "Labelled as snapshot if live API fails",
                    "src/trend_api.py on 127.0.0.1:8765",
                ],
            ),
        ],
    ),
    (
        "7  Frontend applications",
        [
            Box(
                "G1",
                "Static site bundle",
                [
                    "HTML, CSS, JavaScript ES modules",
                    "sites/market-trend-dashboard/dist",
                    "Hosted on OpenAI Sites, manual republish",
                ],
            ),
            Box(
                "G2",
                "Portal home",
                ["Question-led entry to each tool", "Evidence paths and data lineage"],
            ),
            Box(
                "G3",
                "Restaurant tools",
                [
                    "01 Comparison",
                    "02 Inspection Risk + neighborhood triage",
                    "03 Customer Report (3 templates, PDF)",
                    "05 Outdoor Dining (NTA deep links)",
                ],
            ),
            Box(
                "G4",
                "Market Trend Explorer",
                [
                    "Discover, Watchlist, Validated, Monitored",
                    "5-minute refresh, live vs snapshot label",
                ],
            ),
            Box(
                "G5",
                "Interaction states",
                [
                    "Loading, empty, error, stale-result notices",
                    "Keyboard search, shareable links,",
                    "desktop and mobile layouts (E2E tested)",
                ],
            ),
            Box(
                "G6",
                "Not built yet",
                [
                    "06 Neighborhood Opportunity page (PR #7)",
                    "No login, Supabase Auth or client isolation",
                ],
                "planned",
            ),
        ],
    ),
    (
        "8  End users and business outputs",
        [
            Box(
                "H1",
                "Target users (to confirm)",
                ["Gateway consultant or analyst", "New restaurant owner or entrepreneur"],
                "partial",
            ),
            Box(
                "H2",
                "Decisions supported now",
                [
                    "Compare competitors' inspection records",
                    "Prioritize restaurants for review",
                    "Find likely outdoor-dining adopters",
                    "Describe a neighborhood's context",
                ],
            ),
            Box(
                "H3",
                "Deliverables",
                [
                    "Client report (print to PDF)",
                    "Triage lists and candidate CSVs",
                    "Evidence-linked trend review queue",
                ],
            ),
            Box(
                "H4",
                "Not supported yet",
                [
                    "Demand-backed trend or opportunity calls",
                    "Site selection with rent or foot traffic",
                    "Outdoor seating eligibility (compliance)",
                ],
                "planned",
            ),
        ],
    ),
]

BOTTOM_TITLE = "Orchestration, quality and operations (cross-cutting)"
BOTTOM: list[Box] = [
    Box(
        "I1",
        "GitHub Actions: Quality (every push and PR)",
        [
            "pytest 167 passed / 2 skipped, ruff lint + format",
            "39 web unit tests, deno check, production build",
            "Playwright E2E 26 passed (desktop + mobile)",
            "Green on main 46eea93 (2026-11-25)",
        ],
    ),
    Box(
        "I2",
        "GitHub Actions: Weekly market trends",
        [
            "Monday 11:00 UTC: extract, test, publish",
            "Only scheduled run (2026-11-23) failed at",
            "publish: SUPABASE_DB_URL secret not set",
            "No new weekly data since 2026-11-15",
        ],
        "failing",
    ),
    Box(
        "I3",
        "Make targets and manual deployment",
        [
            "make pipeline, enrichment, verify, trend-dashboard",
            "supabase db push (dry-run first), functions deploy",
            "Site republished by hand from local dist/",
            "Core and enrichment refresh is manual",
        ],
    ),
    Box(
        "I4",
        "Missing operations",
        [
            "No monitoring, alerting or uptime SLA",
            "No scheduled core or enrichment refresh",
            "One owner holds every credential",
            "Remote state not auditable from CI",
        ],
        "planned",
    ),
]

# Data-flow edges between adjacent columns (source right -> target left),
# plus "v" edges between stacked boxes in the same column.
EDGES = [
    ("A1", "B1"),
    ("A2", "B3"),
    ("A3", "B3"),
    ("A4", "B3"),
    ("A5", "B4"),
    ("A6", "B5"),
    ("A7", "B6"),
    ("A8", "B7"),
    ("A9", "B7"),
    ("B1", "C1"),
    ("B3", "C4"),
    ("B4", "C4"),
    ("B5", "C5"),
    ("B6", "C5"),
    ("B7", "C6"),
    ("C1", "D1"),
    ("C2", "D2"),
    ("C4", "D1"),
    ("C6", "D6"),
    ("D4", "E1"),
    ("D4", "E2"),
    ("D5", "E3"),
    ("D5", "E4"),
    ("D6", "E6"),
    ("D6", "E7"),
    ("D6", "E8"),
    ("E1", "F1"),
    ("E2", "F1"),
    ("E3", "F1"),
    ("E4", "F1"),
    ("E7", "F3"),
    ("E8", "F3"),
    ("E6", "F5"),
    ("F1", "G3"),
    ("F3", "G4"),
    ("F5", "G4"),
    ("G3", "H2"),
    ("G3", "H3"),
    ("G4", "H3"),
]
V_EDGES = [("C1", "C2"), ("D1", "D2"), ("D2", "D3"), ("D3", "D4")]

OVERVIEW = [
    ("External sources", "6 public datasets", "RSS, news and menu pages", "active"),
    ("Ingestion", "SHA-256 checked snapshots", "Per-source run status", "active"),
    ("Validation", "37 checks, reconciliation", "Entity match, 3-level dedup", "active"),
    ("Storage", "Local DuckDB + Parquet", "Supabase Postgres, RLS", "active"),
    ("Analytics", "Comparison, Risk, Outdoor", "Trend MVP (prototype)", "active"),
    ("Serving", "Edge Function (8 actions)", "Read-only REST views", "security"),
    ("Frontend", "Static portal, 4 tools", "Trend Explorer + fallback", "active"),
    ("Users", "Consultant / new owner", "(to be confirmed)", "partial"),
]


def wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, width=width, break_long_words=False) or [""]


def box_height(box: Box, width: float = COLUMN_W) -> float:
    scale = width / COLUMN_W
    box.wrapped_title = wrap(box.title, int(TITLE_WRAP * scale))
    box.wrapped_lines = [part for line in box.lines for part in wrap(line, int(BODY_WRAP * scale))]
    return PAD * 2 + len(box.wrapped_title) * 16 + 4 + len(box.wrapped_lines) * LINE_H


def layout() -> tuple[float, float, list[dict], list[dict], dict[str, Box], dict]:
    boxes: dict[str, Box] = {}
    lanes: list[dict] = []
    labels: list[dict] = []
    top = MARGIN + TITLE_H + LANE_HEADER_H + 14
    max_bottom = top
    for index, (title, items) in enumerate(COLUMNS):
        x = MARGIN + index * (COLUMN_W + COLUMN_GAP)
        y = top
        for item in items:
            if isinstance(item, tuple):
                labels.append({"x": x + 2, "y": y, "text": item[1].upper()})
                y += GROUP_LABEL_H
                continue
            item.x, item.y, item.w = x, y, COLUMN_W
            item.h = box_height(item)
            boxes[item.key] = item
            y += item.h + BOX_GAP
        max_bottom = max(max_bottom, y)
        lanes.append({"x": x, "title": title})
    lane_bottom = max_bottom + 6
    for lane in lanes:
        lane["y"] = MARGIN + TITLE_H
        lane["h"] = lane_bottom - lane["y"]
    width = MARGIN * 2 + len(COLUMNS) * COLUMN_W + (len(COLUMNS) - 1) * COLUMN_GAP
    band_y = lane_bottom + 28
    inner = width - 2 * MARGIN
    bw = (inner - 3 * 24 - 2 * 16) / 4
    bh = max(box_height(b, bw) for b in BOTTOM)
    for i, b in enumerate(BOTTOM):
        b.x = MARGIN + 16 + i * (bw + 24)
        b.y = band_y + LANE_HEADER_H + 12
        b.w = bw
        b.h = bh
        boxes[b.key] = b
    band = {"x": MARGIN, "y": band_y, "w": inner, "h": LANE_HEADER_H + 24 + bh}
    height = band_y + band["h"] + MARGIN
    return width, height, lanes, labels, boxes, band


def svg_box(box: Box) -> str:
    fill, stroke, dash, text_colour, _ = STATUS_STYLE[box.status]
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    out = [
        f'<rect x="{box.x:.1f}" y="{box.y:.1f}" width="{box.w:.1f}" height="{box.h:.1f}" '
        f'rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.4"{dash_attr}/>',
        f'<rect x="{box.x:.1f}" y="{box.y:.1f}" width="4" height="{box.h:.1f}" rx="2" '
        f'fill="{stroke}"/>',
    ]
    ty = box.y + PAD + 12
    for line in box.wrapped_title:
        out.append(
            f'<text x="{box.x + PAD + 4:.1f}" y="{ty:.1f}" font-size="{TITLE_PX}" '
            f'font-weight="600" fill="{text_colour}">{html.escape(line)}</text>'
        )
        ty += 16
    ty += 3
    for line in box.wrapped_lines:
        out.append(
            f'<text x="{box.x + PAD + 4:.1f}" y="{ty:.1f}" font-size="{BODY_PX}" '
            f'fill="{MUTED if box.status != "planned" else "#6B7280"}">'
            f"{html.escape(line)}</text>"
        )
        ty += LINE_H
    return "\n".join(out)


def legend_svg(x: float, y: float) -> str:
    out = []
    for fill, stroke, dash, _, label in STATUS_STYLE.values():
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        out.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="26" height="14" rx="3" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.4"{dash_attr}/>'
        )
        out.append(
            f'<text x="{x + 33:.1f}" y="{y + 11:.1f}" font-size="11.5" fill="{INK}">'
            f"{html.escape(label)}</text>"
        )
        x += 40 + len(label) * 6.6 + 18
    out.append(
        f'<line x1="{x:.1f}" y1="{y + 7:.1f}" x2="{x + 30:.1f}" y2="{y + 7:.1f}" '
        f'stroke="{MUTED}" stroke-width="1.3" marker-end="url(#arrow)"/>'
    )
    out.append(
        f'<text x="{x + 38:.1f}" y="{y + 11:.1f}" font-size="11.5" fill="{INK}">Data flow</text>'
    )
    return "\n".join(out)


def build_svg() -> tuple[str, dict]:
    width, height, lanes, labels, boxes, band = layout()
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.0f} {height:.0f}" font-family="{FONT}">',
        "<defs><marker id='arrow' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='7' "
        f"markerHeight='7' orient='auto'><path d='M0,0 L10,5 L0,10 z' fill='{MUTED}'/></marker>"
        "</defs>",
        f'<rect width="{width:.0f}" height="{height:.0f}" fill="#FFFFFF"/>',
        f'<text x="{MARGIN}" y="{MARGIN + 24}" font-size="26" font-weight="700" fill="{NAVY}">'
        "NYC Restaurant Intelligence Platform: master architecture</text>",
        f'<text x="{MARGIN}" y="{MARGIN + 48}" font-size="13.5" fill="{MUTED}">'
        "Gateway Solutions, Project 3. Repository state on main 46eea93, 2026-11-25. "
        "Box status is taken from code, migrations, CI runs and open pull requests, "
        "not from plans.</text>",
        legend_svg(MARGIN, MARGIN + 62),
    ]
    for lane in lanes:
        parts.append(
            f'<rect x="{lane["x"] - 8:.1f}" y="{lane["y"]:.1f}" width="{COLUMN_W + 16}" '
            f'height="{lane["h"]:.1f}" rx="8" fill="#FAFBFC" stroke="#E3E7EE"/>'
        )
        parts.append(
            f'<rect x="{lane["x"] - 8:.1f}" y="{lane["y"]:.1f}" width="{COLUMN_W + 16}" '
            f'height="{LANE_HEADER_H}" rx="8" fill="{NAVY}"/>'
        )
        parts.append(
            f'<text x="{lane["x"] + 4:.1f}" y="{lane["y"] + 25:.1f}" font-size="13.5" '
            f'font-weight="600" fill="#FFFFFF">{html.escape(lane["title"])}</text>'
        )
    for label in labels:
        parts.append(
            f'<text x="{label["x"]:.1f}" y="{label["y"] + 14:.1f}" font-size="10" '
            f'font-weight="600" letter-spacing="0.8" fill="{MUTED}">'
            f"{html.escape(label['text'])}</text>"
        )
    # Edges below boxes.
    gap_counts: dict[float, int] = {}
    for src_key, dst_key in EDGES:
        src, dst = boxes[src_key], boxes[dst_key]
        x1, y1 = src.x + src.w, src.y + min(src.h / 2, 28)
        x2, y2 = dst.x, dst.y + min(dst.h / 2, 28)
        k = gap_counts.get(x1, 0)
        gap_counts[x1] = k + 1
        xm = x1 + 10 + (k * 4) % (COLUMN_GAP - 18)
        parts.append(
            f'<path d="M{x1:.1f},{y1:.1f} H{xm:.1f} V{y2:.1f} H{x2 - 1:.1f}" fill="none" '
            f'stroke="{MUTED}" stroke-width="1.2" stroke-opacity="0.85" '
            'marker-end="url(#arrow)"/>'
        )
    for src_key, dst_key in V_EDGES:
        src, dst = boxes[src_key], boxes[dst_key]
        cx = src.x + src.w - 30
        parts.append(
            f'<line x1="{cx:.1f}" y1="{src.y + src.h:.1f}" x2="{cx:.1f}" y2="{dst.y - 1:.1f}" '
            f'stroke="{MUTED}" stroke-width="1.2" marker-end="url(#arrow)"/>'
        )
    parts.append(
        f'<rect x="{band["x"]:.1f}" y="{band["y"]:.1f}" width="{band["w"]:.1f}" '
        f'height="{band["h"]:.1f}" rx="8" fill="#FAFBFC" stroke="#E3E7EE"/>'
    )
    parts.append(
        f'<rect x="{band["x"]:.1f}" y="{band["y"]:.1f}" width="{band["w"]:.1f}" '
        f'height="{LANE_HEADER_H}" rx="8" fill="#3B4A5E"/>'
    )
    parts.append(
        f'<text x="{band["x"] + 16:.1f}" y="{band["y"] + 25:.1f}" font-size="13.5" '
        f'font-weight="600" fill="#FFFFFF">{html.escape(BOTTOM_TITLE)}</text>'
    )
    for box in boxes.values():
        parts.append(svg_box(box))
    parts.append("</svg>")
    return "\n".join(parts), {"width": width, "height": height, "boxes": boxes}


def build_overview_svg() -> str:
    w, gap, bw, bh = 1600, 22, 172, 96
    x0 = (w - (len(OVERVIEW) * bw + (len(OVERVIEW) - 1) * gap)) / 2
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="300" '
        f'viewBox="0 0 {w} 300" font-family="{FONT}">',
        "<defs><marker id='arrow' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='7' "
        f"markerHeight='7' orient='auto'><path d='M0,0 L10,5 L0,10 z' fill='{MUTED}'/></marker>"
        "</defs>",
        f'<rect width="{w}" height="300" fill="#FFFFFF"/>',
    ]
    y = 24
    for i, (title, l1, l2, status) in enumerate(OVERVIEW):
        fill, stroke, dash, _, _ = STATUS_STYLE[status]
        x = x0 + i * (bw + gap)
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        parts.append(
            f'<rect x="{x:.1f}" y="{y}" width="{bw}" height="{bh}" rx="7" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.5"{dash_attr}/>'
        )
        parts.append(f'<rect x="{x:.1f}" y="{y}" width="{bw}" height="28" rx="7" fill="{NAVY}"/>')
        parts.append(
            f'<text x="{x + 10:.1f}" y="{y + 19}" font-size="13" font-weight="600" '
            f'fill="#FFFFFF">{i + 1}  {html.escape(title)}</text>'
        )
        for j, line in enumerate((l1, l2)):
            parts.append(
                f'<text x="{x + 10:.1f}" y="{y + 50 + j * 18}" font-size="11.5" fill="{INK}">'
                f"{html.escape(line)}</text>"
            )
        if i < len(OVERVIEW) - 1:
            parts.append(
                f'<line x1="{x + bw + 2:.1f}" y1="{y + bh / 2}" x2="{x + bw + gap - 2:.1f}" '
                f'y2="{y + bh / 2}" stroke="{MUTED}" stroke-width="1.5" '
                'marker-end="url(#arrow)"/>'
            )
    rows = [
        (
            "Public-data path",
            "DOHMH + NTA + ACS + Dining Out + 311  →  snapshot  →  transform/validate  →  "
            "DuckDB  →  Supabase  →  Edge Function  →  Comparison, Risk, Report, Outdoor",
            "active",
        ),
        (
            "Market-signal path",
            "General and topic RSS + menu pages  →  dedup + candidates  →  private trend schema "
            " →  read-only views  →  Trend Explorer (review queue, no demand data)",
            "partial",
        ),
        (
            "Operations",
            "CI green on every push.  Weekly refresh configured but failing "
            "(missing secret).  Deploys and core refresh are manual.",
            "failing",
        ),
    ]
    for k, (label, text, status) in enumerate(rows):
        fill, stroke, dash, _, _ = STATUS_STYLE[status]
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        ry = 150 + k * 46
        parts.append(
            f'<rect x="{x0:.1f}" y="{ry}" width="{w - 2 * x0:.1f}" height="36" rx="6" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.3"{dash_attr}/>'
        )
        parts.append(
            f'<text x="{x0 + 14:.1f}" y="{ry + 23}" font-size="12.5" font-weight="600" '
            f'fill="{NAVY}">{html.escape(label)}</text>'
        )
        parts.append(
            f'<text x="{x0 + 170:.1f}" y="{ry + 23}" font-size="12" fill="{INK}">'
            f"{html.escape(text)}</text>"
        )
    parts.append("</svg>")
    return "\n".join(parts)


def drawio_style(status: str) -> str:
    fill, stroke, dash, font_colour, _ = STATUS_STYLE[status]
    style = (
        "rounded=1;arcSize=4;whiteSpace=wrap;html=1;align=left;verticalAlign=top;"
        f"spacingLeft=10;spacingTop=4;spacingRight=6;fontSize=11;fontFamily=Inter;"
        f"fillColor={fill};strokeColor={stroke};fontColor={font_colour};strokeWidth=1.4;"
    )
    if dash:
        style += f"dashed=1;dashPattern={dash};"
    return style


def build_drawio(meta: dict) -> str:
    width, height, lanes, labels, boxes, band = layout()
    cells: list[str] = []
    n = 2

    def cell(value: str, style: str, x: float, y: float, w: float, h: float) -> str:
        nonlocal n
        cid = f"c{n}"
        n += 1
        cells.append(
            f'<mxCell id="{cid}" value="{html.escape(value)}" style="{style}" vertex="1" '
            f'parent="1"><mxGeometry x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" '
            'as="geometry"/></mxCell>'
        )
        return cid

    cell(
        "<b>NYC Restaurant Intelligence Platform: master architecture</b><br>"
        "<span style='font-size:12px;color:#5B6B82'>Repository state on main 46eea93, "
        "2026-11-25. Solid navy = active; green = security control; amber dashed = "
        "prototype/partial; grey dotted = planned/not merged; red dashed = configured but "
        "failing.</span>",
        f"text;html=1;align=left;verticalAlign=top;fontSize=22;fontColor={NAVY};"
        "fontFamily=Inter;whiteSpace=wrap;",
        MARGIN,
        MARGIN,
        width - 2 * MARGIN,
        70,
    )
    for lane in lanes:
        cell(
            "",
            "rounded=1;arcSize=2;html=1;fillColor=#FAFBFC;strokeColor=#E3E7EE;",
            lane["x"] - 8,
            lane["y"],
            COLUMN_W + 16,
            lane["h"],
        )
        cell(
            f"<b>{html.escape(lane['title'])}</b>",
            f"rounded=1;html=1;fillColor={NAVY};strokeColor=none;fontColor=#FFFFFF;"
            "fontSize=13;align=left;spacingLeft=12;fontFamily=Inter;",
            lane["x"] - 8,
            lane["y"],
            COLUMN_W + 16,
            LANE_HEADER_H,
        )
    for label in labels:
        cell(
            html.escape(label["text"]),
            f"text;html=1;fontSize=10;fontStyle=1;fontColor={MUTED};align=left;fontFamily=Inter;",
            label["x"],
            label["y"],
            COLUMN_W,
            GROUP_LABEL_H - 2,
        )
    cell(
        "",
        "rounded=1;arcSize=2;html=1;fillColor=#FAFBFC;strokeColor=#E3E7EE;",
        band["x"],
        band["y"],
        band["w"],
        band["h"],
    )
    cell(
        f"<b>{html.escape(BOTTOM_TITLE)}</b>",
        "rounded=1;html=1;fillColor=#3B4A5E;strokeColor=none;fontColor=#FFFFFF;fontSize=13;"
        "align=left;spacingLeft=16;fontFamily=Inter;",
        band["x"],
        band["y"],
        band["w"],
        LANE_HEADER_H,
    )
    ids: dict[str, str] = {}
    for box in boxes.values():
        value = f"<b>{html.escape(box.title)}</b><br>" + "<br>".join(
            f"<span style='color:#5B6B82'>{html.escape(line)}</span>" for line in box.lines
        )
        ids[box.key] = cell(value, drawio_style(box.status), box.x, box.y, box.w, box.h)
    for src_key, dst_key in EDGES:
        cid = f"c{n}"
        n += 1
        cells.append(
            f'<mxCell id="{cid}" style="edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;'
            f"endArrow=block;endFill=1;strokeColor={MUTED};exitX=1;exitY=0.25;entryX=0;"
            f'entryY=0.25;" edge="1" parent="1" source="{ids[src_key]}" '
            f'target="{ids[dst_key]}"><mxGeometry relative="1" as="geometry"/></mxCell>'
        )
    for src_key, dst_key in V_EDGES:
        cid = f"c{n}"
        n += 1
        cells.append(
            f'<mxCell id="{cid}" style="edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;'
            f"endArrow=block;endFill=1;strokeColor={MUTED};exitX=0.9;exitY=1;entryX=0.9;"
            f'entryY=0;" edge="1" parent="1" source="{ids[src_key]}" '
            f'target="{ids[dst_key]}"><mxGeometry relative="1" as="geometry"/></mxCell>'
        )
    master = (
        f'<diagram id="master" name="Master architecture"><mxGraphModel dx="{width:.0f}" '
        f'dy="{height:.0f}" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" '
        f'arrows="1" fold="1" page="1" pageScale="1" pageWidth="{width:.0f}" '
        f'pageHeight="{height:.0f}" math="0" shadow="0"><root><mxCell id="0"/>'
        f'<mxCell id="1" parent="0"/>{"".join(cells)}</root></mxGraphModel></diagram>'
    )

    ov_cells: list[str] = []
    m = 2
    x0, gap, bw, bh = 40, 22, 172, 96
    prev = None
    for i, (title, l1, l2, status) in enumerate(OVERVIEW):
        cid = f"o{m}"
        m += 1
        value = f"<b>{i + 1}  {html.escape(title)}</b><br>{html.escape(l1)}<br>{html.escape(l2)}"
        ov_cells.append(
            f'<mxCell id="{cid}" value="{html.escape(value)}" style="{drawio_style(status)}" '
            f'vertex="1" parent="1"><mxGeometry x="{x0 + i * (bw + gap)}" y="40" '
            f'width="{bw}" height="{bh}" as="geometry"/></mxCell>'
        )
        if prev:
            ov_cells.append(
                f'<mxCell id="o{m}" style="endArrow=block;endFill=1;html=1;'
                f'strokeColor={MUTED};" edge="1" parent="1" source="{prev}" target="{cid}">'
                '<mxGeometry relative="1" as="geometry"/></mxCell>'
            )
            m += 1
        prev = cid
    overview = (
        '<diagram id="overview" name="Overview"><mxGraphModel grid="1" gridSize="10" '
        'page="1" pageWidth="1700" pageHeight="300"><root><mxCell id="0"/>'
        f'<mxCell id="1" parent="0"/>{"".join(ov_cells)}</root></mxGraphModel></diagram>'
    )
    return (
        '<mxfile host="build_architecture_diagram.py" version="24.0.0">'
        f"{master}{overview}</mxfile>\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--no-png", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    svg, meta = build_svg()
    overview = build_overview_svg()
    (args.out / f"{STEM}.svg").write_text(svg, encoding="utf-8")
    (args.out / f"{OVERVIEW_STEM}.svg").write_text(overview, encoding="utf-8")
    (args.out / f"{STEM}.drawio").write_text(build_drawio(meta), encoding="utf-8")
    if not args.no_png:
        import cairosvg  # optional dependency, only needed for PNG previews

        cairosvg.svg2png(bytestring=svg.encode(), write_to=str(args.out / f"{STEM}.png"), scale=2)
        cairosvg.svg2png(
            bytestring=overview.encode(),
            write_to=str(args.out / f"{OVERVIEW_STEM}.png"),
            scale=2,
        )
    print(f"Wrote diagram files to {args.out} ({meta['width']:.0f} x {meta['height']:.0f})")


if __name__ == "__main__":
    main()
