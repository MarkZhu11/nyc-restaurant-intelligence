# Questions for the mentor

NYC Restaurant Intelligence Platform, Gateway Solutions Project 3. Prepared 25 November 2026 from the repository state on `main` at `46eea93`.

The 24 November email already asked six questions: the target user (is it a new restaurant owner?), whether "opportunity" needs demand evidence, whether paid or application-based data is allowed, the scope of outdoor dining, the scope of trend tracking, and priorities with acceptance criteria. This list does not repeat them as they were. It restates them with what the project has learned since, marks them **Follow-up**, and adds the decisions that are still missing (marked **New**).

Each question has a recommended default, so work can continue if the mentor has no preference.

## Ask these five first

### 1. Who is the primary user? (Follow-up)

- **Question:** Is the primary user a Gateway consultant preparing client work, or a new restaurant owner or entrepreneur using the tool directly?
- **Why it is needed:** It sets the wording, the depth of evidence shown, the access model and which unfinished tool comes first.
- **What changes:** A consultant needs richer evidence, exports and private access. An owner needs plain guidance and a location-first flow, and every result needs stronger caveats.
- **Default:** Gateway consultant, internal use.

### 2. Should "opportunity" require at least one demand or economics signal? (Follow-up, with new evidence)

- **Question:** The Neighborhood Opportunity back-test found that new openings went into "gap" neighborhoods at 0.40 times their expected rate and into already crowded ones at 1.59 times. Given that, should an opportunity result require at least one demand or economics signal before it is shown?
- **Why it is needed:** Supply gaps on their own point away from where operators actually open.
- **What changes:** If yes, the next work is adding a demand proxy and PR #7 waits or ships with a warning. If no, the supply view ships as is, with a clear "supply only" label.
- **Default:** Require one approved demand or economics proxy before expanding opportunity scoring.

### 3. Which additional data may be used? (Follow-up, narrowed)

- **Question:** May the project use free official data (NYC DCWP delivery tables, NYS taxable sales), apply for approval-based APIs (Google Trends alpha, Google Ads keyword data), or use paid data such as rent or foot traffic? Does Gateway have private data such as client menus, POS, reservations or website analytics, and are any sources required or banned by company policy?
- **Why it is needed:** Demand is the main missing input, and every candidate source has a different access route and legal posture.
- **What changes:** It decides the next ingestion work and whether a per-client connector is in scope.
- **Default:** Free NYC and NYS data only, plus a Google Trends access application. No scraping of logged-in or partner systems.

### 4. What is the target for the end of the internship? (New)

- **Question:** Should the end result be an internal prototype, a client demo, or a production-ready product?
- **Why it is needed:** It decides how much effort goes into authentication, monitoring and reliability versus analysis.
- **What changes:** "Production" adds login, alerts, an owner for keys and refreshes, and an uptime expectation. A demo needs none of these.
- **Default:** Client-demo quality, hosted privately for Gateway.

### 5. What are the acceptance criteria for each module? (Follow-up, made concrete)

- **Question:** For each remaining module, is "done" a working demo, a back-test above a stated threshold (for example AUC ≥ 0.70), or positive feedback from named users?
- **Why it is needed:** Without criteria, completion cannot be shown, and effort may go to the wrong module.
- **What changes:** It sets the evaluation work. Back-tests already exist for risk (AUC 0.69) and outdoor dining (holdout AUC 0.80–0.82).
- **Default:** Back-test for any score, working demo for descriptive tools.

## Blocking decisions

| # | Question | Why it is needed | What changes | Default |
|---|---|---|---|---|
| 1–5 | See above | | | |
| 6 | **New.** Who will own Supabase, the API keys and the weekly refresh after the internship? | The weekly job has never run successfully because a repository secret is missing, and only one person holds the credentials | Decides who adds the secret, who is alerted, and whether a handoff session is needed | Gateway names one owner; the intern sets the secret and documents it |

## Important product decisions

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

## Nice-to-have clarification

| # | Question | Why it is needed | What changes | Default |
|---|---|---|---|---|
| 15 | Should the dashboard be public, owner-private or team-private? Is Supabase Auth with per-client isolation needed? | The site currently has no login; all data is from public sources | Auth adds roles, policies and a sign-in flow | Team-private, no per-client isolation yet |
| 16 | Is a production SLA with logging and failure alerts required? | There is no monitoring today | Adds alerting for the weekly job and API errors | Basic alerts only |
| 17 | Who can take part in a short user test? | No external user has tried the tools | Gives the first evidence of usefulness | 3–5 Gateway consultants, one workflow each |
| 18 | Are there past client cases or known outcomes that could serve as ground truth? | Back-tests use public outcomes only | Allows testing against real decisions | None assumed |
| 19 | Which handoff items are expected: demo, presentation, technical documentation, handoff session? Should the GitHub repository, live URL and this PDF all be shared? | Decides the final week's work | Scope of handoff material | All of them, plus a 30-minute walkthrough |
