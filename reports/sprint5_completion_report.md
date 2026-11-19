# Sprint 5 Completion Report — Report Customization and Sharing Feasibility

Date: 2026-11-17  
Status: Complete and deployed

## Release

- Production: <https://nyc-restaurant-comparison.exoticskink4.chatgpt.site>
- Site title: `NYC Restaurant Intelligence Tools`
- Site version: 5
- Site deployment: `appgdep_6afd2080090c81918fd9c1d1b6d72da1`
- Git branch: `codex/sprint-5-report-customization`
- Tested feature commit: `c09f8148d74cf1471789addd9fa507e8d493c729`
- Packaged Site source commit: `066acd92716ff6d0db317950624f0b86bbfea851`
- Packaged artifact hash: `sha256:168811a5b1eb915de106bcd0442bd9f2244ebe6e26c5a1442c70dac5996a06da`
- Edge Function change: none; Sprint 5 reuses the existing public read-only contracts
- Database migration: none

The existing public audience and production URL were preserved.

## Delivered

Sprint 5 adds browser-only customization to all three Customer Report Generator templates:

1. **Client name** — optional, 80-character limit, rendered as `Prepared for …` in the report header.
2. **Analyst note** — optional, 600-character limit, rendered as a dedicated report section with
   normalized line breaks.
3. **Report section switches** — type-specific choices for Health/Risk, Competitor, and Neighborhood
   reports, with all sections enabled by default and a one-click restore control.

Each report type retains its own section selection while the page is open. At least one section is
required before generation. Any change to the client name, analyst note, restaurant selection, or
section selection invalidates a previously rendered report so the visible HTML and print/PDF output
cannot silently disagree with the current controls.

All custom text is normalized, bounded, and inserted with DOM `textContent`. It stays in browser
memory and is not sent to Supabase, stored in a URL, persisted after refresh, or included in request
logs.

## Immutable snapshot and sharing assessment

The assessment concludes that immutable snapshots and expiring share links are feasible, but should
not be added to the current unauthenticated public application. A client name and analyst note can be
commercially sensitive; anonymous persistence would have no trustworthy owner or retention subject.

The recommended design is:

- canonical, append-only versioned JSON containing source version IDs, customization, frozen report
  payload, schema version, and a server-computed content hash;
- owner-only creation and reads under Supabase Auth and RLS;
- a separate share-capability table containing only a hash of a 256-bit token, plus expiry and
  revocation timestamps;
- a dedicated throttled read-only Edge endpoint for shared views;
- optional PDFs in a private bucket behind short-lived signed URLs, with JSON remaining canonical.

Implementation is deferred until creator identity, organization ownership, retention, deletion,
share-expiry, and abuse-control policies are approved. The complete proposal is in
`docs/report_snapshot_sharing_feasibility.md`.

## Automated and production verification

| Check | Result |
|---|---:|
| Python suite | 76 passed |
| Ruff check / format check | passed |
| Frontend unit tests | 16 passed |
| Playwright desktop/mobile workflows | 14 passed |
| Static production build | passed |
| Desktop production width | 1,440 / 1,440 client/scroll px |
| Mobile production width | 390 / 390 client/scroll px |
| Live search request | 200 on desktop and mobile |
| Live profile request | 200 on desktop and mobile |
| Failed production requests | 0 |
| Application console errors | 0 |

The live verification generated a customized Health/Risk report, confirmed the client line and
analyst note, omitted `Recent inspection history`, retained `Current snapshot`, exposed the print
control, and found no horizontal overflow at either viewport.

The hosting layer injects a Cloudflare challenge inline script after the repository HTML. The
application's strict `script-src 'self'` policy blocks that optional script and produces one
platform-attributed CSP console message per page. Product scripts and both live API calls complete
successfully. The policy was intentionally not weakened with `unsafe-inline`.

The repeatable production check is `node scripts/verify_sprint5_production.mjs`.

## Sprint 6 recommendation

Proceed with persistence only as an authenticated private-snapshot MVP:

1. choose the Supabase Auth and organization ownership model;
2. approve retention and deletion rules for customer-supplied text;
3. implement append-only snapshot schema, RLS, validation, and owner-only report history;
4. add public share capabilities only after expiry, revocation, rate-limit, and audit tests pass.

Until those gates are complete, browser-only customization plus user-controlled PDF export is the
safer production behavior.
