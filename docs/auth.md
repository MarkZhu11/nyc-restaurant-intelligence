# Sign-in (Supabase Auth)

Mentor request (2026-12-06): add a login function. The core tools (comparison, inspection risk
score, market trends, outdoor dining, What changed) stay public and free. A free account unlocks
the members-only features below (owner request, 2026-12-10).

## Members-only features

| Feature | Signed out | Server-side check |
|---|---|---|
| Neighborhood opportunity (`/tools/neighborhood/`) | Sign-in card; the ranking file is not loaded | None: the ranking is a static file in `dist/` (see note) |
| Analytics assistant (`/tools/assistant/`) | Sign-in card instead of the form | `analytics-assistant` answers POST only with a signed-in user's token (401 otherwise); rate limits count per account |
| Customer report: Print / Save as PDF | "Sign in to print or save as PDF" link; printing the page prints a note instead of the report | None: the PDF is made by the browser |
| Inspection risk: XGBoost second opinion | Sign-in card next to the public rules-based (v2) score | `restaurant-comparison?action=risk_model` needs a signed-in user's token (401 otherwise, never cached); `action=risk` no longer returns the model |
| Market trends: news download | Sign-in link | RLS on `trend_news_articles` (PR #32) |

How it is built:

- Page markup: `data-members="content"` is shown when signed in (or when sign-in is not set up at
  all); `data-members="lock"` is the sign-in card shown when signed out (`web/lib/auth.css`).
  `<a data-sign-in-link>` gets a sign-in URL that returns to the page (`web/lib/auth-boot.mjs`).
- Scripts: `membersUnlocked(auth)` and `whenUnlocked(auth, callback)` in `web/lib/auth.mjs`.
- Edge Functions: `supabase/functions/_shared/signed-in-user.ts` asks Supabase Auth
  (`/auth/v1/user`) who the bearer token belongs to, cached 60 s per token. The function secret
  `MEMBERS_ONLY=false` opens both features to everyone (for a copy of the site without Supabase Auth).
- With no publishable key (`data-auth-state="disabled"`) the pages open every feature, so a copy
  without sign-in loses nothing on the page side.

Note: the neighborhood ranking and the PDF export are gated in the page only. Someone who knows
the URL of `neighborhood_opportunity.json` can still download it. Moving that file behind a check
(a Cloudflare Worker route or a private Supabase Storage bucket) is a possible next step.

The Edge Function changes take effect after the "Supabase deploy" workflow runs with mode
`apply` (or `npx supabase functions deploy restaurant-comparison analytics-assistant`). Until
then the page side already works, and the risk page falls back to the model sent by the old
`action=risk` answer for signed-in users.

## What ships

| Piece | Path (source → published) | Role |
|---|---|---|
| Auth client | `web/lib/auth.mjs` → `/tools/restaurant/lib/auth.mjs` | Fetch client for Supabase Auth REST (`/auth/v1`): sign in, create account, sign out, reset password, token refresh. No supabase-js, so the site stays buildless. |
| Settings | `web/lib/auth-config.mjs` | `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` (public by design). Empty key = sign-in switched off. |
| App-bar control | `web/lib/auth-boot.mjs` + `web/lib/auth.css` | Loaded on every page. Shows **Sign in**, or the account email + **Sign out** (a letter badge on phones). |
| Sign-in page | `sites/market-trend-dashboard/portal/login.html` + `login.js` → `/login.html` | Sign in, create account, forgot password, set new password (from the email link). `?next=/path` returns there afterwards (same-site paths only). |

Sessions live in `localStorage` (`ri-auth-session`) and are shared by every page and tab. The access
token (1 hour) is refreshed automatically a minute before it expires.

## Using it from another tool

```js
import { auth } from "../restaurant/lib/auth.mjs"; // from /tools/<tool>/

auth.getSession();            // {access_token, refresh_token, expires_at, user} or null
await auth.getAccessToken();  // fresh token or null; call before each request
await auth.authHeaders();     // {apikey, Authorization: "Bearer …"} or null
auth.onAuthChange((session) => { /* re-render */ }); // returns unsubscribe
auth.signInUrl();             // "/login.html?next=<this page>"
```

Without imports: `window.RIAuth` is the same object, `<html data-auth-state>` is
`signed-in | signed-out | disabled`, a `ri:auth` event fires on `document`, and any element with
`data-auth="signed-in"` (or `"signed-out"`) is shown only in that state.

Hiding a button is not security. Data that only signed-in users may read must be protected on the
server: RLS policies `to authenticated` on the table / storage bucket, or an Edge Function that
verifies the JWT.

## One-time setup in the Supabase dashboard (free plan)

1. **Project Settings → API Keys**: copy the *Publishable key* (`sb_publishable_…`; the legacy
   *anon* key also works) into `SUPABASE_PUBLISHABLE_KEY` in `web/lib/auth-config.mjs`, then rebuild
   (`python -m src.build_trend_dashboard`) and commit `dist/`. Never use the secret/service-role key.
2. **Authentication → URL Configuration**: Site URL
   `https://nyc-restaurant-intelligence.yz11501.workers.dev`, and add
   `https://nyc-restaurant-intelligence.yz11501.workers.dev/**` to Redirect URLs
   (`supabase/config.toml` holds the same values for local runs).
3. **Authentication → Sign In / Providers → Email**: keep Email enabled. Turn **Confirm email off**
   so people can use the account right away. Supabase's built-in email sender only delivers to
   members of the Supabase project team and is limited to a few emails per hour, so confirmation and
   password-reset emails will not reach outside users until a custom SMTP server is added
   (Authentication → Emails → SMTP; free tiers exist, e.g. Brevo or Resend).

The free plan allows 50,000 monthly active users; accounts use no noticeable database space.

## Tests

- `web/tests/auth.test.mjs` — client logic with a fake fetch (sign in/up, refresh, sign out,
  email links, safe redirects).
- `web/e2e/auth.spec.mjs` — the published site with Supabase mocked: hidden when no key, full
  sign-in → return → sign-out round trip, `data-auth` visibility.
- `web/e2e/members.spec.mjs` — members-only pages signed out, signed in and without sign-in;
  the risk-model and PDF cases are in `web/e2e/restaurant-comparison.spec.mjs`.
- `supabase/functions/_shared/signed-in-user.test.ts` — `deno test` for the server-side check.
