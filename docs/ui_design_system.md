# UI design system · "Evidence ledger"

The portal, the three restaurant tools, and Market Trends share one visual
language. It is designed around what this product is: a decision tool built on
public administrative records, where every answer must be explainable and
traceable.

## Principles

1. **Question first.** Each tool page opens with the question it answers
   ("Which of these restaurants has the stronger inspection record?") and the
   reading rules that apply, instead of a marketing hero.
2. **Inputs beside the answer.** On desktop the inputs live in a left rail and
   stay visible next to the results, so changing the selection never means
   scrolling back up. Before a result exists, the canvas previews what will
   appear and where the data comes from.
3. **Everything traceable.** Results carry a provenance stamp (data date, core
   snapshot ID, enrichment ID). Identifiers such as CAMIS, violation codes,
   dataset IDs, and snapshot IDs are set in monospace so they read as record
   keys. The portal has a data lineage table.
4. **Explain, then score.** The risk score sits on a 0–100 scale with the four
   band thresholds visible. A composition bar shows each component sized by
   its maximum points and filled by what the restaurant earned; missing
   components are hatched.
5. **Comparable charts.** Score trend small multiples share one y-scale that
   starts at 0, with the A (0–13), B (14–27), and C (28+) grade bands shaded.
6. **Colour means something.** Neutral surfaces; one green accent for actions;
   semantic colours only for grades and risk bands; four series colours that
   follow a restaurant through chips, cards, table headers, and charts.
7. **The deliverable looks different.** The client report is the only surface
   that uses a serif headline and a paper sheet, because it is the one thing
   that leaves the workspace.

## Tokens

Defined at the top of `web/styles.css` and mirrored in
`sites/market-trend-dashboard/portal/portal.css` and
`sites/market-trend-dashboard/trend/styles.css`. Change all three together.

| Token | Use |
| --- | --- |
| `--bg`, `--surface`, `--surface-2` | page, panels, quiet fills |
| `--ink`, `--ink-2`, `--muted`, `--faint` | text hierarchy |
| `--accent` (`#0f5b45`) | primary actions, active states |
| `--positive`, `--watch`, `--warning`, `--negative` | grade / band semantics |
| `--series-1` … `--series-4` | selected restaurants |
| `--sans`, `--mono`, `--serif` | UI text, identifiers & numbers, report headline |

Numbers use `font-variant-numeric: tabular-nums` everywhere.

## References

Studied for ideas, not copied: the `interface-design` and `frontend-design`
Claude skills, the `data-dense-design` skill, Matthew Ström's essay on UI
density, and "How white space killed an enterprise app" (UX Collective).
