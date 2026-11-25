# Architecture diagrams

| File | Purpose |
|---|---|
| `nyc_restaurant_intelligence_master_architecture.drawio` | Editable source. Open in diagrams.net or the Draw.io desktop app. Page 1 is the master diagram, page 2 a simplified overview. |
| `nyc_restaurant_intelligence_master_architecture.svg` | Vector export of the master diagram, used in the final summary PDF. |
| `nyc_restaurant_intelligence_master_architecture.png` | 2x raster preview (5360 px wide). |
| `nyc_restaurant_intelligence_architecture_overview.svg` / `.png` | Simplified eight-layer overview. |

All five files are generated from one spec in `scripts/build_architecture_diagram.py`, so the
Draw.io, SVG and PNG versions cannot drift apart. To change the diagram, edit the spec and run
`make architecture-diagram`. Manual edits in Draw.io are fine for one-off use, but they are
overwritten the next time the script runs.

Box status reflects the repository on `main` at `46eea93` (2026-11-25):

- navy solid: active and verified in code, tests or run reports;
- green: security control;
- amber dashed: working prototype or partial;
- grey dotted: planned, evaluated but not active, or in an unmerged pull request;
- red dashed: configured but failing (the weekly trend workflow).
