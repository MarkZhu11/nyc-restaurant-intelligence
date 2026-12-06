# Sign-in (Supabase Auth)

Mentor request (2026-12-06): add a login function. Every tool stays public and free; an account
only unlocks extras such as downloading the trending-news data.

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
