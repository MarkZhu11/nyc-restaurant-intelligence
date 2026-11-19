# Weekly multi-trend phase 1 report

Date: 2026-11-16

## Actual run

- completed week: 2026-11-09 through 2026-11-15;
- public RSS queries: 6/6 available;
- fetched metadata records: 141;
- rule-accepted observations: 69;
- published weekly cards: 3;
- optional model: not configured; rules-only fallback verified;
- current-week eligible mentions: 0 for all three topics;
- opportunity conclusions: 0.

No fixture or synthetic record was published as current market evidence.

## Remote verification

- catalog rows: 3;
- latest trend/geography rows: 4, including the earlier MN0201 Matcha card;
- history rows: 4;
- evidence rows: 42;
- REST requests with the publishable key: HTTP 200 for all four views;
- identical weekly publication: `already_published=true`;
- each view: `security_invoker=true`;
- anon write privileges: none;
- raw weekly-run access for anon: denied.

## Product result

The owner-private dashboard now loads live Supabase data, offers three topic
selectors, displays weekly history and freshness, and refreshes every five
minutes. A new database publication does not require a dashboard deployment.

Deployment:
https://nyc-restaurant-market-context.exoticskink4.chatgpt.site

## Not yet complete

The scheduled workflow is prepared but not active until committed to the default
branch with `SUPABASE_DB_URL` configured. Topic-specific supply and menu panels
and a validated open-source model benchmark belong to the next phases.

