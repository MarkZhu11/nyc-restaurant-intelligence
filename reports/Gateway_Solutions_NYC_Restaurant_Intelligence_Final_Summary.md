<div class="cover" markdown="1">

<div class="cover-org">Gateway Solutions · Project 3 · Data Scientist Internship</div>

# NYC Restaurant Intelligence and Business Analytics Platform

<div class="cover-sub">Internship Project Summary, Current Capabilities, System Architecture, and Next-Stage Decisions</div>

<div class="cover-line">A reusable, evidence-first analytics platform that turns NYC public restaurant, inspection and neighborhood data into explainable comparison, inspection-risk and outdoor-dining tools, with a separate and deliberately gated prototype for market signals.</div>

| | |
|---|---|
| Prepared by | YanHan Zhu, Data Scientist Intern |
| Report date | 25 November 2026 |
| Code version | `main` at commit `46eea93` (52 commits, 8 merged pull requests, 2 open) |
| Data version | DOHMH snapshot `20261104T160158Z` (source data as of 2026-10-30); enrichment `20261110T031004Z` |
| Live portal | nyc-restaurant-market-context.exoticskink4.chatgpt.site |
| Basis of this report | Repository code, 20 Supabase migrations, configs, tests, committed run reports, GitHub Actions history and pull requests, re-checked on 25 Nov 2026 |

<div class="cover-note">Status labels used throughout: <b>Completed and verified</b> (in code on <code>main</code>, tested, with a run artifact), <b>Working prototype</b> (runs end to end, but evidence or scope is not production grade), <b>Partially implemented</b>, <b>Evaluated but not active</b>, and <b>Planned / not implemented</b>.</div>

</div>

## 1. Executive summary

**What Project 3 asked for.** The mentor brief listed seven modules: a Restaurant Market Trend Tracker, a Location Opportunity Analyzer, a Competition and Market Gap Analyzer, a Restaurant Comparison Tool, an Inspection Risk Analyzer, an Outdoor Dining Opportunity Analyzer and a Customer Report Generator, built on a reproducible data foundation.

**Where the platform stands.** The project began as a single-dataset ETL exercise on the NYC DOHMH inspection file. It is now a working platform with an immutable, validated data pipeline, a secured Supabase backend, one read-only API, and a hosted portal with four tools. Four of the seven modules are in production, one is a gated prototype, and two are built as one tool that is still in an open pull request.

**Most important working results**

1. **Validated data foundation.** 294,707 raw rows become 31,422 restaurants, 92,767 inspections and 287,430 violations with 0 errors and 0 quarantined rows. 37 of 37 independent validation checks pass, and reruns of the same snapshot do not duplicate data.
2. **Neighborhood enrichment.** 99.96% of geocoded restaurants are placed in a 2020 NTA, with 2024 ACS demographics and Dining Out licenses attached through auditable matching.
3. **Restaurant Comparison and Customer Report Generator** are live: two to four restaurants side by side, and three client-ready report templates that print to PDF.
4. **Inspection Risk Score v2** is a back-tested triage index (AUC 0.69 on 14,717 restaurants, up from 0.63 for v1), with neighborhood ranking lists and NYC 311 complaints shown as context. 311 was tested and deliberately left out of the score because it added only +0.001 AUC.
5. **Outdoor Dining Opportunity v1** is live. It flags 22 neighborhoods with above-average outdoor dining and ranks 5,865 restaurants there that have no license, with an adoption score that reached AUC 0.80 to 0.82 on later holdout periods.
6. **Security model.** RLS is enabled on every table, browsers get no direct table access, and the only service-role credential lives inside the Supabase Edge Function runtime.
7. **Engineering quality.** 167 Python tests, 39 frontend unit tests and 26 desktop and mobile end-to-end tests pass in CI on the current `main`.

**Decisions the product supports today.** Comparing a restaurant's inspection record with competitors, deciding which restaurants to review first, finding restaurants that resemble outdoor-dining adopters, and describing a neighborhood's restaurant supply and demographics.

**Decisions it cannot support yet.** Any claim about consumer demand, whether a cuisine or concept is a validated market trend, where a new restaurant will succeed (no rent, foot traffic or sales data), and whether a specific storefront is legally eligible for outdoor seating.

The main open issue is direction rather than engineering. The Neighborhood Opportunity back-test showed that new openings cluster in already saturated neighborhoods (1.59 times their expected share) and avoid "gap" neighborhoods (0.40 times). Supply gaps alone are therefore not a reliable opportunity signal. Section 8 asks the mentor which user, which decision and which data sources to build for next.

<div class="page-break"></div>

## 2. Work completed by stage

Listed in the order the work was done. Dates are from the repository's completion reports, pull requests and CI history.

| # | Stage (dates) | What was built and why | Output and user value | Current limit | Status |
|---|---|---|---|---|---|
| 1 | Define, setup, understand (Nov 4) | Scope, data dictionary, business semantics; environment, lock file, pre-commit | Shared rules such as "CAMIS is a string" and "1900-01-01 means not inspected" | — | <span class="s ok">Completed and verified</span> |
| 2 | Sample, extract, profile (Nov 4) | API paging tests; full CSV snapshot with retries, SHA-256 and atomic publish; 27-column contract | Immutable, traceable raw data | One full snapshot so far (2026-11-04) | <span class="s ok">Completed and verified</span> |
| 3 | Model, transform, load, validate, deliver (Nov 4–9) | Three-table model, typed staging, quarantine, reconciliation, transactional DuckDB load, 37 independent checks, single pipeline command | Correct restaurant, inspection and violation counts; idempotent reruns; clean-room reproduction | Snapshot-current state only, no history between snapshots | <span class="s ok">Completed and verified</span> |
| 4 | Enrichment (Nov 9–10) | 2020 NTA spatial join, tract crosswalk, 2024 ACS, Dining Out matching, NTA KPI mart | Neighborhood context for every tool | ACS is a 5-year estimate; Dining Out is one license snapshot | <span class="s ok">Completed and verified</span> |
| 5 | Supabase publishing (Nov 9–10) | Transactional, idempotent publishers with commit markers; RLS and no client grants | Same validated data served remotely | Publishing is run by hand | <span class="s ok">Completed and verified</span> |
| 6 | Comparison serving layer and Edge Function (Nov 15–16) | `security_invoker` views readable only by the service role, behind a GET-only Deno function with input validation and caching | Restaurant Comparison Tool, live | — | <span class="s ok">Completed and verified</span> |
| 7 | Inspection Risk Analyzer (Nov 16, v2 Nov 19) | v1 rules audited and replaced; v2 chosen by an as-of back-test | Triage score with explained components and evidence level | Triage only, not a prediction of food safety | <span class="s ok">Completed and verified</span> |
| 8 | Customer Report Generator (Sprints 4–5) | Three report templates built on the existing API, customizable in the browser | Client-readable PDF reports | Reuses existing metrics only | <span class="s ok">Completed and verified</span> |
| 9 | Market Trend MVP and validity sprint (Nov 15) | Evidence, signal and trend schema; Dining Out supply momentum; two-sided Trend Card; Matcha attention and menu spike; 67-item RSS dedup benchmark | Traceable card that refuses to claim opportunity without demand data | Supply is all licenses, not topic-specific; menu data is one snapshot | <span class="s pr">Working prototype</span> |
| 10 | Weekly topic monitoring (Nov 16) | Three configured topics, rule-backed observations, four read-only views, scheduled workflow | Live monitored-topic cards in the Trend Explorer | One live week; scheduled refresh has never succeeded | <span class="s pr">Working prototype</span> |
| 11 | Trend Discovery (Nov 16–18) | Five general feeds, three-level deduplication, candidate extraction, Discovery Score separate from evidence coverage, human promotion CLI, 12-week historical frame | Review queue of candidates with evidence links | 2 candidates, 0 validated trends; historical frame not comparable with live frame | <span class="s pr">Working prototype</span> |
| 12 | Unified portal and UI redesign (Nov 16–25) | One static bundle, portal home, "evidence ledger" layout, loading, empty, error and stale states, keyboard search, shareable links | One place to use every tool on desktop and mobile | No login; republished by hand | <span class="s ok">Completed and verified</span> |
| 13 | Risk neighborhood triage and 311 (PR #6, Nov 24) | 311 matching (69.9%), back-test of 311 as a feature, per-NTA ranking | Ranked review list per neighborhood; 311 shown as context | 311 is unverified complaints | <span class="s ok">Completed and verified</span> |
| 14 | Outdoor Dining Opportunity v1 (PRs #8 and #10, Nov 24–25) | Penetration tiers, back-tested adoption score, compliance slot, precomputed candidate mart for the largest NTA | Candidate list per neighborhood, deep links | Supply side only; compliance not assessed | <span class="s ok">Completed and verified</span> |
| 15 | Neighborhood Opportunity v1 (PR #7) | Location ranking for 197 residential NTAs and peer-based cuisine gaps, with a back-test | Shows supply gaps do not predict openings | Not merged; now conflicts with `main`; not deployed | <span class="s pa">Partially implemented</span> |
| 16 | Public context and policy sources (PR #5) | Extractors for liquor licenses, taxable sales, City Record, Federal Register, Council Legistar | Policy and economic context layer | Not merged, never run on live data, no database or UI | <span class="s ev">Evaluated but not active</span> |
| 17 | Testing, CI and documentation (throughout) | pytest, ruff, web unit tests, Playwright E2E, Deno type check, ADRs, runbooks | Every push is checked automatically | No monitoring or alerting in production | <span class="s ok">Completed and verified</span> |

<div class="page-break"></div>

### Completed items by category

| Category | Completed | Partial or prototype | Planned or missing |
|---|---|---|---|
| **Data foundation** | Public-data ingestion; raw preservation with hashes; cleaning, normalization and validation; duplicate handling; CAMIS identity; inspection and violation model; NTA mapping; ACS and Dining Out enrichment; refresh runbooks | Refresh is manual and has run once per source | Scheduled core refresh; snapshot-to-snapshot change history |
| **Database and backend** | Local DuckDB; Supabase schemas; 20 versioned migrations; publishers; serving views and marts; RLS and grants; Edge Function with 8 actions; read-only REST contract; cache headers; snapshot fallback; idempotent publication | — | Supabase Auth, multi-user roles, client isolation |
| **Analytics** | Restaurant profile; neighborhood KPI; comparison; Inspection Risk v2 with triage; Outdoor Dining v1; confidence and decision gates | Market signals; evidence documents; trend snapshots; Trend Cards; weekly topic monitoring; trend history (12 weeks, historical frame only) | Location and gap tool not merged; demand-backed opportunity |
| **Non-dataset intelligence** | RSS ingestion; rule-based extraction; alias matching; URL, content-hash and exact-title dedup; TF-IDF and character-trigram duplicate candidates; source-family classification; evidence traceability | Website and menu extraction (4 official pages, one snapshot) | General-corpus discovery at scale; menu history |
| **Frontend** | Static HTML, CSS and JS shell; dynamic API requests; four tool pages; Trend Explorer with history and evidence links; loading, empty, error and stale states; static validated fallback; responsive layout | Neighborhood Opportunity page (in PR #7 only) | Authentication or private access gate |
| **Engineering quality** | Tests; lint and format; data contracts; documentation and ADRs; Makefile; migrations aligned with SQL tests on an embedded PostgreSQL; index and timeout fix for the largest NTA | Deployment is scripted but run by hand | Production monitoring, alerting, SLA |

<div class="page-break"></div>

## 3. Data and evidence assets

### Structured public datasets

| Dataset | Source and ID | Used for | Status |
|---|---|---|---|
| DOHMH Restaurant Inspection Results | NYC Open Data `43nn-pn8j` | Core restaurants, inspections, violations, cuisine, CAMIS; snapshot 2026-11-04, 294,707 rows | <span class="s ok">Active</span> |
| 2020 NTA boundaries | NYC Open Data `9nt8-h7nd` | 262 neighborhood polygons for the spatial join | <span class="s ok">Active</span> |
| 2020 census tract to NTA crosswalk | NYC Open Data `hm78-6dwm` | 2,327 tracts, used to roll ACS up to NTAs | <span class="s ok">Active</span> |
| ACS 2024 5-year estimates | US Census API (key) | Population, income, poverty, renting, education, commute, with margins of error | <span class="s ok">Active</span> |
| Dining Out NYC | NYC Open Data `fpeh-f7ci` | 2,539 license rows; outdoor dining status and license issuance as a supply signal | <span class="s ok">Active</span> |
| NYC 311 service requests | NYC Open Data `erm2-nwe9` | 85,707 food complaints (2021-01 to 2026-11) shown as risk context; not scored | <span class="s ok">Active</span> |
| NYS liquor licenses, NYS taxable sales, City Record, Federal Register, NYC Council Legistar | Socrata and REST APIs | Extractors and 13 offline tests exist in PR #5 only | <span class="s ev">Evaluated, not active</span> |
| GDELT DOC 2.0 | Public API | Tried for the historical frame; stopped after rate limits and 0.5 completeness | <span class="s ev">Evaluated, not active</span> |
| DCWP delivery tables, Google Trends, Google Ads, MenuStat, Common Crawl, OpenTable, Toast | Various | Assessed in the demand-source review as possible demand or menu-history sources | <span class="s pl">Planned / not implemented</span> |

### Non-dataset evidence sources

| Source | Role | Status |
|---|---|---|
| Eater NY, Gothamist, What Now New York, Secret NYC, QSR Magazine (general RSS) | Topic-agnostic discovery frame `nyc_restaurant_editorial_v1`. First run: 85 documents, 22 relevant, 4 of 5 feeds succeeded | <span class="s ok">Active</span> (one published run) |
| Google News RSS and Secret NYC search, three topics | Monitoring frame for Matcha cafés, Omakase and Korean fried chicken. First run: 141 documents, 69 observations | <span class="s ok">Active</span> (one published run) |
| Google News RSS, two fixed general queries | 12-week historical frame (460 documents, 2026-08-24 to 2026-11-15) used to test history logic | <span class="s pr">Experimental</span>, not comparable with the live frame |
| Official menu pages of four Matcha businesses | Menu presence in the attention spike | <span class="s pr">Experimental</span>, one snapshot |
| What Now New York search RSS | Topic search for the spike | <span class="s ev">Disabled</span> (HTTP 429) |
| Optional open-source LLM endpoint | Would label rule-ambiguous events, with verbatim evidence checks | <span class="s ev">Not configured</span>; all runs are rules only |
| Restaurant websites at scale, policy and government releases | Menu history and policy context | <span class="s pl">Planned</span> (policy sources in open PR #5) |

**What the data does not contain.** No consumer demand at cuisine or neighborhood level, no rent, foot traffic, reviews, reservations or sales, no topic-specific supply (Dining Out supply counts every license in an NTA), and no history across DOHMH snapshots.

<div class="page-break"></div>

## 4. Current product capabilities

| User task | How it works today | Status |
|---|---|---|
| **Restaurant profile and comparison** | Search by name, compare two to four restaurants: grades, scores, last five inspections, repeated violations, NTA and ACS context, peer benchmarks | <span class="s ok">Live</span> |
| **Inspection and violation risk review** | One restaurant's Risk Score v2 with its four components and an evidence level. With thin evidence the band is withheld | <span class="s ok">Live</span> |
| **Neighborhood triage list** | Restaurants ranked by risk within each NTA, with 12-month 311 counts; 188 of 221 NTAs ranked | <span class="s ok">Live</span> (API and page on `main`) |
| **NTA and neighborhood context** | NTA KPI mart: population, restaurant density, cuisine concentration, poverty, renting, education, commute | <span class="s ok">Live</span> |
| **Outdoor dining context** | Citywide rate 6.6%; NTA tiers; candidates ranked by adoption score with flags for likely missed license matches, shared addresses and stale records | <span class="s ok">Live</span> |
| **Customer report generation** | Health and Risk Profile, Competitor Comparison, Neighborhood Market Profile, printable to PDF | <span class="s ok">Live</span> |
| **Location and cuisine-gap ranking** | Re-weightable ranking of 197 residential NTAs and peer-based cuisine gaps | <span class="s pa">In open PR #7</span> |
| **Evidence-backed Trend Card** | Two-sided card: supply activity, attention, menu presence, demand. Demand is null, so the card returns `insufficient_evidence` | <span class="s pr">Prototype</span> |
| **Weekly monitored topics and history** | Three configured topics with catalog, latest, history and evidence views; refreshes every 5 minutes from Supabase | <span class="s pr">Prototype</span>; one live week |
| **Discovery review queue** | Candidates from general feeds ranked by Discovery Score, with a separate evidence-coverage measure and source links | <span class="s pr">Prototype</span>; 2 candidates, 0 validated |
| **Source evidence inspection** | Every card links to the documents, hashes and spans behind it | <span class="s ok">Live</span> |
| **Read-only API** | One Edge Function with 8 GET actions; SELECT-only browser views for trends; a local trend API for development | <span class="s ok">Live</span> |

### Market Trend: what it is and is not

- **Monitoring vs discovery.** The platform monitors three preconfigured topics. It also runs a small topic-agnostic candidate queue over five general RSS feeds for human review. **It does not yet automatically discover validated market trends from a broad information corpus.** The queue has produced two candidates ("Opening", "Doughnut Shop") and no validated trend.
- **Signal status.** Attention: measured from RSS. Supply: Dining Out license issuance for the whole NTA, not topic-specific. Menu: four official pages, one snapshot, no change measured. Demand: not measured.
- **Safety gate.** When demand is unknown, every card is forced to `market_opportunity_status = insufficient_evidence` and recommended actions are limited to further investigation. This is enforced in the database schema and in tests.
- **Persistence.** Cross-week computation reads stored weekly metrics. Validation requires 12 consecutive comparable weeks from the same sampling frame. The live frames have one week each, so persistence is not yet evaluated. The 12-week history exists only for the separate Google News frame.
- **Human review.** Promotion from candidate to monitored topic is a command-line action written to an audit log. The dashboard is read-only.

<div class="page-break"></div>

## 5. System architecture overview

<figure><img src="../docs/architecture/nyc_restaurant_intelligence_architecture_overview.svg" alt="Architecture overview"><figcaption>Simplified flow. The full master diagram is on the next page and in <code>docs/architecture/</code> as Draw.io, SVG and PNG.</figcaption></figure>

**How to read the architecture.** Two evidence paths share one backend but are reported separately.

- **Public-data path.** Official datasets are captured as immutable, hashed snapshots. They are profiled, transformed, validated and loaded into DuckDB on the owner's machine, then published to Supabase in single transactions. SQL views compute comparison, risk and outdoor metrics. A Deno Edge Function holding the service-role key serves them to the static portal.
- **Market-signal path.** RSS feeds and menu pages are deduplicated, turned into candidates and weekly metrics, and stored in a private schema. The browser reads only published cards through SELECT-only views with a publishable key. If the live API fails, the page shows a bundled, validated snapshot and labels it as such.
- **Security boundary.** Every table has RLS. The browser roles have no table grants. Restaurant data reaches the browser only through the Edge Function, and trend data only through views that expose published rows.
- **Operations.** Continuous integration runs on every push. Deployment, core data refresh and site publishing are manual. The weekly trend workflow is configured but has not yet run successfully.

**Status colours in the master diagram.** Navy: active and verified. Green: security control. Amber dashed: prototype or partial. Grey dotted: planned, evaluated or not merged. Red dashed: configured but failing.

<div class="arch-page" markdown="1">

<img src="../docs/architecture/nyc_restaurant_intelligence_master_architecture.svg" alt="Master architecture diagram">

</div>

## 6. Reliability, security and engineering quality

### Verification re-run for this report (25 Nov 2026)

| Check | Result | Where |
|---|---|---|
| `pip check` | No broken requirements | Clean Python 3.12 environment |
| Smoke test | Passed | `python -m src.smoke_test` |
| pytest | **167 passed, 2 skipped** | Skips need local data snapshots not in Git. SQL tests apply every migration to an embedded PostgreSQL |
| ruff lint and format | All checks passed; 146 files formatted | |
| Frontend unit tests | **39 of 39 passed** | `node --test web/tests/*.test.mjs` |
| Frontend build | Succeeded | `node scripts/build_web.mjs` |
| CI on `main` (`46eea93`) | Success, including Deno type check and **26 Playwright E2E tests** on desktop and mobile | GitHub Actions run 45547265071 |
| Weekly trend workflow | **Failed** on its only scheduled run (2026-11-23): `SUPABASE_DB_URL` secret not set | GitHub Actions |
| Remote Supabase and live site | **Not re-checked.** Outbound access to Supabase and the site is blocked from both the cloud workspace and the linked computer's sandbox | Last committed evidence: publish reports and the 2026-11-18 discovery audit |

### Controls in place

| Area | Control | Status |
|---|---|---|
| Idempotency | Same snapshot or artifact again means verify only, no new rows; checked in tests and publish reports | <span class="s ok">Verified</span> |
| Raw and manifest checks | Hash, size, row count and 27-column contract checked before any stage; failures stop the run | <span class="s ok">Verified</span> |
| Deduplication | Canonical URL, content hash and exact title for documents; event clusters for one story covered by several outlets; TF-IDF and trigram duplicates are candidates only | <span class="s ok">Verified</span> on a 60-record benchmark |
| Entity matching | Spatial join 99.96%; Dining Out `auto_accepted` vs `needs_review`; 311 exact address or single-CAMIS BBL (69.9%) | <span class="s ok">Verified</span> |
| Provenance | Every published row carries snapshot or run IDs; every card links to document hashes and evidence spans | <span class="s ok">Verified</span> |
| Confidence decomposition | Data, metric and business-inference confidence stored separately; Discovery Score kept apart from evidence coverage | <span class="s ok">Verified</span> |
| Unknown-demand gate | Database constraint plus tests force `insufficient_evidence` | <span class="s ok">Verified</span> |
| Schema and migrations | 20 forward-only migrations; never edited after apply; dry-run before push | <span class="s ok">Verified</span> |
| RLS and grants | RLS on every table; `anon` and `authenticated` have no table grants; `auto_expose_new_tables = false` | <span class="s ok">Verified</span> in migrations and 2026-11-18 audit |
| `security_invoker` views | 12 restaurant views readable by `service_role` only; 7 trend views SELECT-only on published rows | <span class="s ok">Verified</span> |
| Edge Function | GET only, input validation, bounded limits, timeouts, no upstream error details, request logs without search text | <span class="s ok">Verified</span> |
| Secrets | Service-role key only in the Supabase runtime; frontend holds only the project URL and publishable key; `.env` is ignored | <span class="s ok">Verified</span> by code search |
| Static fallback | Bundled, manifest-validated JSON, labelled as snapshot | <span class="s ok">Verified</span> |
| Cache and refresh | 60 s browser and 300 s CDN cache; Trend Explorer polls every 5 minutes; serving marts rebuilt by one command | <span class="s pa">Manual refresh</span> |
| Performance | Candidate mart indexed by NTA fixed the 8-second timeout for MN0502 | <span class="s ok">Merged</span>; production rollout of the mart not re-checked |

<div class="page-break"></div>

## 7. Current limitations and next development

### Limitations, most important first

1. **No consumer demand.** No source measures demand at cuisine or neighborhood level. Trend and opportunity outputs are therefore limited to attention and supply.
2. **Supply gaps do not predict openings.** In the Neighborhood Opportunity back-test, openings went to gap cells at 0.40 times their expected rate and to crowded cells at 1.59 times. More supply-only modelling is unlikely to help until demand or economics data is added.
3. **Snapshots, not history.** One DOHMH snapshot, one Dining Out snapshot and one menu snapshot. Risk and outdoor back-tests rely on dates inside a single snapshot, which brings survivor bias.
4. **Proxies.** Dining Out issuance stands in for supply activity; editorial coverage for attention; 311 for complaints. None is a business outcome.
5. **Trend history.** Live frames have one week. Twelve comparable weeks are needed before any trend can be validated, and the weekly job is not running.
6. **Discovery scale.** Five general feeds, about 20 relevant documents a week, and human promotion by command line only.
7. **No user validation.** No external user test has been run.
8. **Operations.** No scheduled core refresh, monitoring or alerting. Deployment and site publishing are manual, and one person holds every credential.
9. **Access model.** No authentication, roles or client isolation. All data shown is public-source data.
10. **Outdoor compliance.** The compliance table exists but is empty; candidates are not checked for sidewalk width or zoning.

### Next development

| Priority | Work | Why |
|---|---|---|
| **Must complete** | Add the `SUPABASE_DB_URL` Actions secret and confirm one successful weekly run | Without it, no trend history accumulates |
| | Confirm the PR #10 candidate mart and Edge Function are deployed, then republish the site from an up-to-date `main` | The local checkout is 4 merged PRs behind `main` |
| | Resolve PR #7: rename its migration (it reuses version `20261124230000`) and `sql/061`, then merge or close. Decide PR #5 the same way | Both PRs now conflict with `main` |
| | Link Outdoor Dining from the portal home page | It is reachable only as tab 05 inside the restaurant tools |
| **Recommended** | Add one demand or economics proxy the mentor approves (DCWP delivery tables, NYS taxable sales, or Google Trends if access is granted) | Unlocks the opportunity questions without paid data |
| | Schedule a monthly DOHMH and Dining Out snapshot with a change report | Real history for openings, closures and risk |
| | Short user test with 3 to 5 target users on one workflow | First evidence of usefulness |
| | Basic monitoring: failed workflow and Edge Function error alerts | Makes the weekly job safe to rely on |
| **Future enhancement** | Outdoor compliance checks from free city layers; menu history via an allowlist; browser-based review for discovery; Supabase Auth and client isolation if the tool goes to clients | Only after the mentor confirms scope |

**Do not extend without new evidence:** more supply-only opportunity scoring, trend claims before 12 weeks of comparable history, or LLM-based trend labelling without a larger labelled holdout.

<div class="page-break"></div>

## 8. Questions for the mentor

The 24 November email already asked about the target user, demand versus supply, paid data, outdoor-dining scope, trend scope, and priorities and acceptance criteria. The questions below build on those with what has been learned since, and add the deployment and handoff decisions. The same list, with fuller wording for the first five, is in `reports/mentor_questions.md`.

### Five questions to ask first

| # | Question | Why it is needed | What changes | Default if no preference |
|---|---|---|---|---|
| 1 | Who is the primary user: a Gateway consultant preparing client work, or a new restaurant owner using the tool directly? | Decides language, depth, access model and which tool comes first | Consultant: richer evidence and exports, private access. Owner: simpler guidance, location-first | Gateway consultant, internal use |
| 2 | Since supply gaps did not predict openings, should "opportunity" require at least one demand or economics signal? | The back-test shows supply-only gaps point away from where operators open | Yes: add a demand proxy before expanding. No: ship the supply view with a clear warning | Require one approved demand or economics proxy |
| 3 | Which free or approval-based data may be used (DCWP delivery tables, NYS taxable sales, Google Trends alpha), and does Gateway have private data such as client menus, POS or reservations? | Demand is the main missing input; this decides what can be added | Determines the next ingestion work | Use free NYC and NYS data only; apply for Google Trends |
| 4 | What is the target for the end of the internship: internal prototype, client demo, or production-ready product? | Decides how much effort goes to auth, monitoring and SLA versus analysis | Production adds auth, alerts and an owner; a demo does not | Client-demo quality, internal hosting |
| 5 | What are the acceptance criteria per module: a working demo, a back-test above a threshold, or user feedback? | Without criteria, "done" cannot be shown | Sets the evaluation work for each remaining module | Back-test for scores, demo for descriptive tools |

### Remaining blocking decision

| # | Question | Why it is needed | What changes | Default |
|---|---|---|---|---|
| 6 | **New.** Who will own Supabase, the API keys and the weekly refresh after the internship? | The weekly job has never run successfully because a repository secret is missing, and only one person holds the credentials | Decides who adds the secret, who is alerted, and whether a handoff session is needed | Gateway names one owner; the intern sets the secret and documents it |

### Important product decisions

| # | Question | Why it is needed | What changes | Default |
|---|---|---|---|---|
| 7 | **Follow-up.** Should the trend product monitor known topics, or try to discover unknown ones? | Discovery exists only as a small review queue (2 candidates, 0 validated) | Discovery needs more sources and a review UI; monitoring needs only topic choices | Monitor known topics, keep the discovery queue as a human-reviewed side panel |
| 8 | **New.** Is a human-in-the-loop review step acceptable for promoting a candidate to a monitored topic? | Automated promotion is not reliable on current evidence | If yes, build a browser review screen; if no, discovery stays internal | Yes, a named reviewer approves each promotion |
| 9 | **New.** What counts as a validated trend? | The current gate (12 comparable weeks, at least 4 events in 4 weeks, 50% growth, 2 source families) is an MVP choice | Thresholds and the wording on every card | Keep the current gate and recalibrate after 12 live weeks |
| 10 | **New.** Wait 12 weeks for live history, or validate on a historical backfill? | The 12-week backfill uses a different sampling frame and cannot be compared with live data | Backfill speeds up method checks but cannot support claims | Backfill for method checks only; live history for claims |
| 11 | **Follow-up.** Which signal matters most commercially: media, menu, supply, search, reservations or transactions? | Each needs a different source and cost | Decides the next signal to add | Supply plus search |
| 12 | **New.** Should Neighborhood Opportunity (PR #7) be merged as a supply-only view with warnings, or held until a demand proxy exists? | It is built and tested but conflicts with `main` and is not deployed | Merge and deploy, or park it | Merge with a visible "supply only" warning |
| 13 | **Follow-up.** For outdoor dining, is the market view enough, or is a per-restaurant compliance check needed? | v1 answers the market question; the compliance table exists but is empty | Compliance needs five more city datasets and rule thresholds confirmed against current Dining Out NYC rules | Market view only for now |
| 14 | **New.** Which primary use case should the remaining time focus on: comparison, location selection, risk analysis or market trends? | Four directions compete for the same time | Sets the order of the next milestones | Risk and outdoor (already back-tested), then location once a demand proxy exists |

### Nice-to-have clarification

| # | Question | Why it is needed | What changes | Default |
|---|---|---|---|---|
| 15 | Should the dashboard be public, owner-private or team-private? Is Supabase Auth with per-client isolation needed? | The site currently has no login; all data is from public sources | Auth adds roles, policies and a sign-in flow | Team-private, no per-client isolation yet |
| 16 | Is a production SLA with logging and failure alerts required? | There is no monitoring today | Adds alerting for the weekly job and API errors | Basic alerts only |
| 17 | Who can take part in a short user test? | No external user has tried the tools | Gives the first evidence of usefulness | 3–5 Gateway consultants, one workflow each |
| 18 | Are there past client cases or known outcomes that could serve as ground truth? | Back-tests use public outcomes only | Allows testing against real decisions | None assumed |
| 19 | Which handoff items are expected: demo, presentation, technical documentation, handoff session? Should the GitHub repository, live URL and this PDF all be shared? | Decides the final week's work | Scope of handoff material | All of them, plus a 30-minute walkthrough |

<div class="page-break"></div>

## Appendix A. Evidence map

| Result | Code | Database | Tests | Docs and reports | Command |
|---|---|---|---|---|---|
| Snapshot pipeline | `src/extract.py`, `profile.py`, `transform.py`, `load.py`, `validate.py`, `pipeline.py` | `sql/001`, `002`, `020` | `test_extract`, `test_transform`, `test_load`, `test_validate`, `test_pipeline` | `docs/pipeline.md`, `reports/data_quality_report.md`, `stage11_completion_report.md` | `make pipeline` |
| Enrichment | `src/enrichment.py`, `publish_enrichment.py` | migrations `20261110022531`, `20261110022701` | `test_enrichment` | `docs/enrichment_pipeline.md`, `stage12_enrichment_completion_report.md` | `make enrichment` |
| Supabase core publish | `src/publish_supabase.py`, `check_supabase.py` | `20261109211133` | `test_publish_supabase`, `test_schema_sql` | `docs/supabase.md`, `supabase_publish_report.json` | `make publish-supabase` |
| Comparison and API | `supabase/functions/restaurant-comparison/index.ts`, `web/app.js` | `20261115075019`, `20261115185021`, `20261116025454` | `test_serving_layer`, `web/e2e/restaurant-comparison.spec.mjs` | `docs/restaurant_comparison_tool.md` | `make verify-web` |
| Risk v2 and triage | `src/risk_backtest.py`, `risk_backtest_311.py`, `complaints_311.py`, `neighborhood_triage.py`, `web/lib/risk.mjs`, `triage.mjs` | `20261119180000`, `20261124220000` | `test_risk_rules_sql`, `test_risk_311_sql`, `test_complaints_311` | `docs/risk_score_methodology.md`, `neighborhood_triage_and_311.md`, `risk_backtest_v2.json`, `risk_backtest_311.json` | `make risk-backtest-311` |
| Customer reports | `web/report.js`, `web/lib/report.mjs` | uses `profile`, `compare` | `web/tests/report.test.mjs` | `docs/customer_report_generator.md` | — |
| Outdoor Dining v1 | `src/outdoor_dining_opportunity.py`, `outdoor_dining_backtest.py`, `refresh_serving_marts.py`, `web/outdoor.js` | `20261124230000`, `20261125040000` | `test_outdoor_dining_sql`, `test_outdoor_dining_backtest`, `web/e2e/outdoor-dining.spec.mjs` | `docs/outdoor_dining_opportunity.md`, `outdoor_dining_backtest.json` | `make outdoor-dining` |
| Market Trend MVP | `src/market_trends.py`, `attention_signals.py`, `two_sided_trends.py`, `publish_market_trends.py` | `20261115062716`, `20261115073853`, `20261115202753` | `test_market_trends`, `test_attention_signals`, `test_two_sided_trends` | `docs/market_trend_mvp.md`, ADR 0002–0004 | `make two-sided-trends` |
| Weekly monitoring | `src/weekly_market_trends.py`, `publish_weekly_market_trends.py`, `open_source_ai.py` | `20261116172611`, `20261116172617` | `test_weekly_market_trends`, `test_open_source_ai` | `docs/weekly_market_trends.md`, ADR 0005 | `make weekly-market-trends` |
| Discovery | `src/discovery_ingestion.py`, `candidate_*.py`, `event_deduplication.py`, `trend_evaluation.py`, `topic_promotion.py`, `publish_trend_discovery.py` | `20261116213647`, `20261117022734` | `test_trend_discovery`, `test_market_trend_serving_sql` | `docs/trend_discovery.md`, ADR 0006, `trend_discovery_feasibility_report.md` | `make trend-discovery` |
| Portal and Trend Explorer | `sites/market-trend-dashboard/`, `src/build_trend_dashboard.py`, `trend_api.py` | trend views | `test_trend_api`, web tests | `docs/ui_design_system.md` | `make trend-dashboard` |
| CI and scheduling | `.github/workflows/quality.yml`, `weekly-market-trends.yml` | — | all of the above | `docs/clean_environment_verification.md` | `make verify` |
| Architecture and this report | `scripts/build_architecture_diagram.py`, `scripts/build_final_summary_pdf.py` | — | — | `docs/architecture/`, this file | `make final-summary` |

## Appendix B. Differences found between documents and code

Where these disagree, this report follows the code, the latest migrations and the CI results. Items 1–5 were corrected in the same pull request as this report; items 6–9 need a code, merge or deployment step and are listed under "Must complete" in Section 7.

1. **Weekly automation.** The README describes the weekly refresh as part of a production-ready Discovery MVP. The workflow's only scheduled run (2026-11-23) failed because the `SUPABASE_DB_URL` secret is missing, so no data has been added since the manual run for the week ending 2026-11-15.
2. **Discovery migrations.** `sql/README.md` says the two Discovery migrations are not yet applied; `docs/supabase.md` and `docs/trend_discovery.md` record that they were applied on 2026-11-18 and audited.
3. **Risk components.** `docs/customer_report_generator.md` still describes a seven-component risk profile. The live score is v2 with four components.
4. **Site URL.** `docs/restaurant_comparison_tool.md` names an earlier hosted URL; the README names the unified portal.
5. **Next-stage plan.** `docs/next_stage.md` was last updated on 2026-11-16 and does not mention Risk v2, 311, Outdoor Dining or Neighborhood Opportunity.
6. **Portal home.** The home page links four tools; Outdoor Dining is reachable only as tab 05 inside the restaurant tools.
7. **Open pull requests.** PR #7 adds migration version `20261124230000`, which `main` already uses for Outdoor Dining, plus a second `sql/061` file. Both PR #7 and PR #5 now show merge conflicts.
8. **Local checkout.** The owner's local repository is at the PR #4 merge (`0a9a4e7`), four merged PRs behind `main`. A site republished from that folder would ship an older bundle.
9. **Deployment state.** Production deployment of the PR #10 candidate mart and the PR #6 311 data could not be re-checked from this environment.
