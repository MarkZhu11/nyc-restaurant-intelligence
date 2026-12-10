# Handoff guide: moving Restaurant Intelligence to a new owner

This guide is for the team that takes over the project. It lists every account, setting and
secret the system uses, gives two ways to move it, and ends with a runbook for day-to-day care.
Everything that ties the code to one owner lives in **one file**, `config/deployment.json`, and
one command rewrites every copy of it.

## 1. What you are receiving

| Part | Where it runs | Account it needs | Cost today |
|---|---|---|---|
| Code, docs, data pipeline | GitHub repository | GitHub (organization recommended) | Free |
| Daily refresh of Market Trends, live smoke test, CI | GitHub Actions | Same repository | Free minutes |
| Website (static, buildless; `sites/market-trend-dashboard/dist`) | Cloudflare Worker with static assets (`wrangler.jsonc`) | Cloudflare | Free plan |
| Restaurant / inspection / neighborhood data, sign-in, news store | Supabase (Postgres, Auth, Edge Functions) | Supabase | Free plan (0.5 GB database) |
| AI weekly trend summary | GitHub Models through the workflow token, or any OpenAI-compatible API | Optional LLM provider | Free by default |
| Restaurant snapshot pipeline (DuckDB) | Any Mac or Linux machine | None (public NYC Open Data) | Free |

All data sources are free and public (NYC Open Data, NYS Open Data, Census ACS, City Record,
Federal Register, Google News RSS, Wikipedia page views). No paid source is used.

## 2. Settings that identify the owner: `config/deployment.json`

| Key | Meaning | Public? |
|---|---|---|
| `supabase_url` | `https://<project-ref>.supabase.co` | Yes |
| `supabase_publishable_key` | Supabase *publishable* (or legacy *anon*) key; empty switches sign-in off | Yes, by design. RLS decides what it can read |
| `site_url` | The published website origin | Yes |
| `worker_name` | Cloudflare Worker name (also the first part of `*.workers.dev`) | Yes |

Copies of these values must also sit in the static site (`web/config.js`, the CSP in
`web/index.html`, `web/lib/auth-config.mjs`, the assistant's `runtime-config.js`, the built
`dist/` files), in `supabase/config.toml`, the workflows and the docs. Do not edit them by hand:

```bash
make configure ARGS="--supabase-url https://<ref>.supabase.co \
  --publishable-key sb_publishable_... \
  --site-url https://<worker>.<your-subdomain>.workers.dev --worker-name <worker>"
make deployment-check      # also part of `make verify` and the Quality workflow
```

`apply` rewrites `config/deployment.json` and every managed file, including the committed
`dist/` copies; `check` fails CI if any copy drifts. Historical reports under `reports/` are left
as they were on purpose. The command refuses a secret / service-role key.

## 3. Settings and secrets inventory

Values are never committed. `make doctor` shows which ones are set (never their values);
`make doctor GITHUB=1` also checks the repository's Actions secrets and variables.
`tests/test_doctor.py` fails if a workflow or Edge Function starts reading a name that is not in
this list.

### GitHub Actions: Settings → Secrets and variables → Actions

| Name | Kind | Needed for | If missing |
|---|---|---|---|
| `SUPABASE_ACCESS_TOKEN` | secret | `supabase-deploy.yml` (Supabase → Account → Access Tokens) | Deploy workflow stops with a clear error |
| `SUPABASE_DB_PASSWORD` | secret | `supabase-deploy.yml` (Project Settings → Database) | Same |
| `SUPABASE_SERVICE_ROLE_KEY` | secret | `market-trend-board.yml` stores each run's headlines for signed-in download (Project Settings → API Keys → secret key) | Step is skipped; the board still refreshes |
| `SUPABASE_DB_URL` | secret | `weekly-market-trends.yml` (manual, legacy Supabase trend tables) | That manual workflow fails; nothing else uses it |
| `LLM_API_KEY` | secret | AI weekly summary with your own provider | Falls back to GitHub Models, then a template summary |
| `NYC_COUNCIL_LEGISTAR_TOKEN` | secret | NYC Council bills in the policy summary (free token from council.nyc.gov) | Source recorded as skipped |
| `OPEN_SOURCE_LLM_BASE_URL` | secret | `weekly-market-trends.yml` optional LLM | Rules-only text |
| `SITE_URL` | variable | `live-smoke.yml` target | Uses `site_url` from `config/deployment.json` |
| `SUPABASE_URL` | variable | news store target | Uses the URL from `config/deployment.json` |
| `NEWS_KEEP_DAYS` | variable | news retention window | 90 days |
| `LLM_BASE_URL` | variable | OpenAI-compatible endpoint for the summary | GitHub Models |
| `LLM_MODEL` | variable | Model name for the summary | Built-in default |
| `OPEN_SOURCE_LLM_MODEL` | variable | `weekly-market-trends.yml` | Rules-only text |

`GITHUB_TOKEN` is provided by GitHub. In an organization, allow **GitHub Models** (organization
settings → Models) if you want the free AI summary, and keep **Actions → General → Workflow
permissions** at "Read and write" so the daily refresh can commit to `main`.

### Local `.env` (copy of `.env.example`, ignored by Git)

| Name | Needed for |
|---|---|
| `SUPABASE_DB_URL` | `make publish-*` targets that load data into Supabase (session pooler URL, `sslmode=require`) |
| `SUPABASE_SERVICE_ROLE_KEY` | Running `python -m src.trend_news_store` by hand |
| `SUPABASE_PROJECT_URL` | `make check-supabase`; keep equal to `supabase_url` |
| `SUPABASE_PUBLISHABLE_KEY` | `make check-supabase` |
| `CENSUS_API_KEY` | `make enrichment` (ACS demographics; free key from api.census.gov) |
| `NYC_OPEN_DATA_APP_TOKEN` | Higher NYC Open Data rate limits (optional) |
| `NYC_COUNCIL_LEGISTAR_TOKEN` | `make public-context` Council source (optional) |
| `YOUTUBE_API_KEY` | Optional YouTube attention adapter (off by default) |
| `OPEN_SOURCE_LLM_BASE_URL` / `OPEN_SOURCE_LLM_MODEL` | Optional local LLM |

### Supabase Edge Function secrets (`npx supabase secrets set NAME=value`)

`SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are injected by Supabase automatically. The
analytics assistant also reads `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_FALLBACK_MODEL`,
`LLM_REASONING_EFFORT` and `LLM_MAX_TOKENS`; without `LLM_API_KEY` it answers from its built-in
catalog only. Its abuse limits are `ASSISTANT_PER_IP_PER_MINUTE` (default 4),
`ASSISTANT_PER_IP_PER_DAY` (40) and `ASSISTANT_GLOBAL_PER_DAY` (400); for signed-in users they count
per account. `MEMBERS_ONLY` (default on) makes the assistant and the XGBoost risk model answer only
signed-in users; set it to `false` only for a copy of the site that has no Supabase Auth.

### Cloudflare

No secrets. Workers Builds is connected to the GitHub repository and runs `npx wrangler deploy`
on every push to `main` (see `docs/deploy_cloudflare_pages.md`).

## 4. Option A (recommended): transfer in place

Nothing is rebuilt and no data is reloaded. About an hour of clicking.

1. **GitHub.** Settings → General → Transfer ownership → the new organization. Issues, pull
   requests and history move; old links redirect; repository secrets stay with the repository
   ([GitHub docs](https://docs.github.com/en/repositories/creating-and-managing-repositories/transferring-a-repository)).
   Then enable Actions if the organization requires it, and run `make doctor GITHUB=1`.
2. **Supabase.** Project Settings → General → Transfer project → the new organization. The project
   ref, URL, API keys, database, Auth users, Edge Functions and their secrets stay the same, usually
   with no downtime; only team access and billing change
   ([Supabase docs](https://supabase.com/docs/guides/platform/project-transfer/what-changes)).
   So `supabase_url` and the publishable key do not change.
3. **Cloudflare.** A Worker cannot be moved between accounts. In the new account: Workers & Pages
   → Create → Import a repository → this repository; Build command empty, Deploy command
   `npx wrangler deploy`. The address becomes `https://<worker>.<new-subdomain>.workers.dev`
   (or add a custom domain).
4. **Point the code at the new site:**
   `make configure ARGS="--site-url https://<worker>.<new-subdomain>.workers.dev --worker-name <worker>"`,
   run the tests, commit to `main`.
5. **Supabase Auth URLs.** Authentication → URL Configuration: set Site URL to the new site and add
   `<site>/**` to Redirect URLs (`supabase/config.toml` already holds the same values after step 4).
6. **Verify** with section 6, then delete the old Worker in the previous Cloudflare account.

## 5. Option B: fresh copy into accounts you already own

Use this when the previous owner keeps their copy, or when you want a clean history.

1. **Repository.** Create an empty private repository, then
   `git clone --mirror <old-url> && cd <name>.git && git push --mirror <new-url>`.
   Secrets do not copy: add them from section 3.
2. **Supabase.** Create a project (US East matches the current one). Add the secrets
   `SUPABASE_ACCESS_TOKEN` and `SUPABASE_DB_PASSWORD`, run
   `make configure ARGS="--supabase-url https://<new-ref>.supabase.co --publishable-key sb_publishable_..."`,
   commit, then run **Actions → Supabase deploy → mode: preview** and read the plan. Run it again
   with **mode: apply** to create every table, view, policy and both Edge Functions.
3. **Load data** (from a Mac or Linux machine with `make setup` done and `SUPABASE_DB_URL` in
   `.env`):

   ```bash
   python -m src.pipeline --extract        # new immutable DOHMH snapshot + DuckDB
   make enrichment                          # NTA, ACS, Dining Out (needs CENSUS_API_KEY)
   make publish-supabase publish-enrichment
   make risk-model SNAPSHOT_DIR=data/staging/<id> ENRICHMENT_DIR=data/enrichment/staging/<id>
   make publish-risk-model SCORES_DIR=output/risk_model/<id>
   make neighborhood-opportunity publish-neighborhood-opportunity
   ```

   The free database holds about one snapshot (0.5 GB). Check size before loading a second one.
4. **Cloudflare, Auth URLs, verify:** steps 3–6 of Option A.

## 6. Verify a handover

- `make setup` on a clean machine ends with `make doctor` and no `!!` lines.
- **Quality** workflow green on `main` (unit, SQL contract, web, E2E tests and `deployment-check`).
- **Live site smoke test** workflow (manual run) green against the new `site_url`.
- **Supabase deploy → preview** says the remote database is up to date.
- **Market trend board** manual run commits a refresh and the site shows today's date.
- Sign in on `/login.html` (needs the publishable key and the Auth URLs from Option A step 5).

## 7. What runs by itself

| Workflow | When | What it does | Writes to |
|---|---|---|---|
| `market-trend-board.yml` | Daily 11:00 UTC + manual | Fetches free sources, builds Market Trends, commits JSON + `dist/`; stores headlines in Supabase when the key is set | `main`, Supabase (news only) |
| Cloudflare Workers Builds | Every push to `main` | Publishes `dist/` | Website |
| `live-smoke.yml` | Daily 12:30 UTC + manual | Opens every page on desktop and phone | Nothing |
| `quality.yml` | Every push and PR | Full test suite + `deployment-check` | Nothing |
| `supabase-deploy.yml` | Manual only | Preview or apply migrations and Edge Functions | Supabase when `apply` |
| `weekly-market-trends.yml` | Manual only | Legacy Supabase trend tables | Supabase |
| Dependabot | Monthly | One grouped PR for GitHub Actions versions | PR only |

## 8. Runbook

**Weekly (5 minutes).** Open the Actions tab: Market trend board and Live smoke should be green.
A red board run usually means one free source was down; the next day's run normally recovers.
Re-run once by hand; if it fails twice, read the job log for the failing source name.

**Monthly.**
- Merge the Dependabot PR once Quality is green.
- Supabase → Reports → Database size. Stay under ~450 MB of the 0.5 GB free limit. Trend news is
  kept for `NEWS_KEEP_DAYS` (90) and pruned automatically (`docs/trend_news_store.md`).
- `make doctor GITHUB=1` to spot an expired or missing secret.

**Every 3–6 months: refresh restaurant data.** Run the Option B step 3 commands for a new
snapshot. On the free plan, replace the previous snapshot instead of adding one (see the
maintenance SQL under `sql/maintenance/`). Re-run the risk model and neighborhood opportunity
afterwards.

**Change hosting or Supabase project.** `make configure ARGS=...` (section 2), commit, push.

**Rotate a key.** Create the new key in the provider, update the GitHub secret / `.env` /
`supabase secrets set`, then revoke the old key. A new publishable key goes through
`make configure ARGS="--publishable-key ..."`.

**Something looks wrong on the site.** Run Live smoke with the `site_url` input; it prints the
HTTP status and title of each page. Cloudflare → Worker → Deployments can roll back to the
previous build in one click.

**Database migrations.** Add a file to `supabase/migrations/` (and its mirror under `sql/` if
the tests cover it), run **Supabase deploy → preview**, review, then **apply**.

## 9. Personal items to clean up after handover

- `.openai/hosting.json` and the `*.chatgpt.site` addresses in old reports: leftovers from the first
  hosting service, owned by the previous developer. Safe to delete.
- Collaborator access on GitHub, Supabase team members and the old Cloudflare Worker of the
  previous owner.
- Git history keeps the previous author's commits; that is normal and harmless.
- `reports/` files describe the project as it was on their date and keep old addresses on purpose.

## 10. Where to read next

- `README.md`: stages, data layers and commands.
- `docs/architecture/`: the master architecture diagram.
- `docs/pipeline.md`, `docs/supabase.md`, `docs/deploy_cloudflare_pages.md`, `docs/auth.md`,
  `docs/trend_news_store.md`, `docs/market_trends_free_sources.md`: one topic each.
