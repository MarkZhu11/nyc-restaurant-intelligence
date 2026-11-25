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

## Interaction details

Shared by the comparison, risk, and report tools (`web/search.js`,
`web/lib/search-ui.mjs`):

- **Search is a keyboard combobox.** ↑/↓/Home/End move through results, Enter
  adds the highlighted (or first) result, Esc closes and then clears. The
  matching part of each name is highlighted. An empty result explains what to
  try instead (part of the name, an 8-digit CAMIS, a ZIP code).
- **Recently viewed.** Focusing an empty search box offers the last six
  restaurants used in any tool. They are stored in `localStorage` on this
  device only.
- **`/` focuses search** for the tool on screen (not while typing).
- **The inputs explain the disabled button.** With one restaurant selected
  the rail says "Add one more restaurant to compare"; at four it says the
  maximum is reached.
- **Stale results are flagged.** If the selection changes after a result was
  computed, a sticky banner names what the result still shows, the result
  dims, and one button re-runs it.
- **Shareable links.** The address bar always reflects what is on screen:
  `?tool=comparison&camis=a,b` and `?tool=risk&camis=a` reopen and re-run the
  same result. "Copy link" copies it; snapshot IDs copy on click.
- **Loading feedback.** While a result loads, a progress line runs above the
  canvas and the previous content dims instead of jumping.
- **Focus follows the result.** After a result loads, focus moves to its
  heading so keyboard and screen-reader users land on the answer.
- **Column hover.** Hovering a comparison table highlights that restaurant's
  column, so one restaurant can be read top to bottom.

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
