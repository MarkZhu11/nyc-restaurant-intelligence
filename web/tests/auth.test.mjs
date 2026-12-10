import assert from "node:assert/strict";
import test from "node:test";

import {
  AuthError,
  SESSION_KEY,
  createAuthClient,
  friendlyMessage,
  loginPagePath,
  membersUnlocked,
  parseRedirectHash,
  safeNext,
  toSession,
  whenUnlocked,
} from "../lib/auth.mjs";

const URL_ = "https://project.supabase.co";
const KEY = "sb_publishable_test";

function memoryStorage(initial = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
    data,
  };
}

function fakeFetch(routes) {
  const calls = [];
  const impl = async (url, init) => {
    const parsed = new URL(url);
    const key = `${init.method} ${parsed.pathname}${parsed.searchParams.has("grant_type") ? `?${parsed.searchParams.get("grant_type")}` : ""}`;
    calls.push({ key, url: parsed, init, body: init.body ? JSON.parse(init.body) : undefined });
    const route = routes[key];
    if (!route) throw new Error(`unexpected ${key}`);
    const { status = 200, body } = typeof route === "function" ? route(calls.at(-1)) : route;
    return { ok: status < 400, status, text: async () => (body === undefined ? "" : JSON.stringify(body)) };
  };
  impl.calls = calls;
  return impl;
}

const NOW = 1_800_000_000_000;
const tokenBody = (over = {}) => ({
  access_token: "access-1",
  refresh_token: "refresh-1",
  expires_in: 3600,
  expires_at: NOW / 1000 + 3600,
  user: { id: "u1", email: "owner@example.com" },
  ...over,
});
const location = { origin: "https://site.example", pathname: "/tools/market-trends/index.html", search: "?tab=discover", hash: "" };

function client({ routes = {}, storage = memoryStorage(), key = KEY, now = NOW } = {}) {
  const fetchImpl = fakeFetch(routes);
  const auth = createAuthClient({ url: URL_, key, storage, fetchImpl, now: () => now, location });
  return { auth, fetchImpl, storage };
}

test("without a publishable key the client is off and reports signed out", async () => {
  const { auth } = client({ key: "", storage: memoryStorage({ [SESSION_KEY]: JSON.stringify(tokenBody()) }) });
  assert.equal(auth.configured, false);
  assert.equal(auth.getSession(), null);
  assert.equal(await auth.getAccessToken(), null);
  await assert.rejects(auth.signIn("a@b.co", "password1"), (e) => e.code === "not_configured");
});

test("sign in stores the session, sends the apikey and tells listeners", async () => {
  const { auth, fetchImpl, storage } = client({ routes: { "POST /auth/v1/token?password": { body: tokenBody() } } });
  const seen = [];
  auth.onAuthChange((s) => seen.push(s?.user?.email ?? null));
  const session = await auth.signIn("  owner@example.com ", "secret-pass");
  assert.equal(session.access_token, "access-1");
  assert.equal(auth.isSignedIn(), true);
  assert.deepEqual(seen, ["owner@example.com"]);
  const call = fetchImpl.calls[0];
  assert.equal(call.init.headers.apikey, KEY);
  assert.deepEqual(call.body, { email: "owner@example.com", password: "secret-pass" });
  assert.equal(JSON.parse(storage.getItem(SESSION_KEY)).refresh_token, "refresh-1");
  assert.deepEqual(await auth.authHeaders(), { apikey: KEY, Authorization: "Bearer access-1" });
});

test("wrong password surfaces Supabase's error code with a plain message", async () => {
  const { auth } = client({
    routes: { "POST /auth/v1/token?password": { status: 400, body: { code: 400, error_code: "invalid_credentials", msg: "Invalid login credentials" } } },
  });
  const error = await auth.signIn("owner@example.com", "nope").catch((e) => e);
  assert.ok(error instanceof AuthError);
  assert.equal(error.code, "invalid_credentials");
  assert.equal(friendlyMessage(error), "Email or password is wrong.");
  assert.equal(auth.getSession(), null);
});

test("sign up checks the email and password before calling the API", async () => {
  const { auth, fetchImpl } = client();
  await assert.rejects(auth.signUp("not-an-email", "longenough"), (e) => e.code === "email_address_invalid");
  await assert.rejects(auth.signUp("owner@example.com", "short"), (e) => e.code === "weak_password");
  assert.equal(fetchImpl.calls.length, 0);
});

test("sign up signs in at once when email confirmation is off", async () => {
  const { auth, fetchImpl } = client({ routes: { "POST /auth/v1/signup": { body: tokenBody() } } });
  const result = await auth.signUp("owner@example.com", "longenough");
  assert.equal(result.needsConfirmation, false);
  assert.equal(auth.getUser().email, "owner@example.com");
  assert.equal(fetchImpl.calls[0].url.searchParams.get("redirect_to"), "https://site.example/login.html");
});

test("sign up waits for the email when confirmation is on, and spots existing accounts", async () => {
  const pending = client({ routes: { "POST /auth/v1/signup": { body: { id: "u2", email: "new@example.com", identities: [{ id: "i" }] } } } });
  assert.deepEqual(await pending.auth.signUp("new@example.com", "longenough"), { session: null, needsConfirmation: true });
  assert.equal(pending.auth.getSession(), null);

  const existing = client({ routes: { "POST /auth/v1/signup": { body: { id: "u3", identities: [] } } } });
  await assert.rejects(existing.auth.signUp("old@example.com", "longenough"), (e) => e.code === "user_already_exists");
});

test("an access token near expiry is refreshed once, even with parallel callers", async () => {
  const stale = tokenBody({ expires_at: NOW / 1000 + 30 });
  let refreshes = 0;
  const { auth } = client({
    storage: memoryStorage({ [SESSION_KEY]: JSON.stringify(stale) }),
    routes: {
      "POST /auth/v1/token?refresh_token": ({ body }) => {
        refreshes += 1;
        assert.equal(body.refresh_token, "refresh-1");
        return { body: tokenBody({ access_token: "access-2", refresh_token: "refresh-2" }) };
      },
    },
  });
  const [a, b] = await Promise.all([auth.getAccessToken(), auth.getAccessToken()]);
  assert.equal(a, "access-2");
  assert.equal(b, "access-2");
  assert.equal(refreshes, 1);
  assert.equal(auth.getSession().refresh_token, "refresh-2");
});

test("a rejected refresh token signs the user out", async () => {
  const stale = tokenBody({ expires_at: NOW / 1000 - 10 });
  const { auth, storage } = client({
    storage: memoryStorage({ [SESSION_KEY]: JSON.stringify(stale) }),
    routes: { "POST /auth/v1/token?refresh_token": { status: 400, body: { error_code: "refresh_token_not_found", msg: "Invalid Refresh Token" } } },
  });
  assert.equal(await auth.getAccessToken(), null);
  assert.equal(auth.getSession(), null);
  assert.equal(storage.getItem(SESSION_KEY), null);
});

test("sign out clears the session even if the API call fails", async () => {
  const { auth, storage, fetchImpl } = client({
    storage: memoryStorage({ [SESSION_KEY]: JSON.stringify(tokenBody()) }),
    routes: { "POST /auth/v1/logout": { status: 500, body: {} } },
  });
  await auth.signOut();
  assert.equal(auth.getSession(), null);
  assert.equal(storage.getItem(SESSION_KEY), null);
  assert.equal(fetchImpl.calls[0].init.headers.Authorization, "Bearer access-1");
});

test("email links: recovery tokens become a session, errors are reported", async () => {
  const { auth } = client({ routes: { "GET /auth/v1/user": { body: { id: "u1", email: "owner@example.com" } } } });
  const done = await auth.completeRedirect(`#access_token=a9&refresh_token=r9&expires_in=3600&token_type=bearer&type=recovery`);
  assert.deepEqual(done, { type: "recovery" });
  assert.equal(auth.getSession().access_token, "a9");
  assert.equal(auth.getUser().email, "owner@example.com");

  const failed = parseRedirectHash("#error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired");
  assert.equal(failed.error.code, "otp_expired");
  assert.equal(friendlyMessage(failed.error), "This link has expired. Ask for a new one.");
  assert.equal(parseRedirectHash("#tab=discover"), null);
});

test("password reset and update", async () => {
  const { auth, fetchImpl } = client({
    storage: memoryStorage({ [SESSION_KEY]: JSON.stringify(tokenBody()) }),
    routes: {
      "POST /auth/v1/recover": { body: {} },
      "PUT /auth/v1/user": { body: { id: "u1", email: "owner@example.com" } },
    },
  });
  await auth.sendPasswordReset("owner@example.com");
  assert.equal(
    fetchImpl.calls[0].url.searchParams.get("redirect_to"),
    "https://site.example/login.html?mode=update",
  );
  await assert.rejects(auth.updatePassword("short"), (e) => e.code === "weak_password");
  await auth.updatePassword("a-new-password");
  assert.deepEqual(fetchImpl.calls[1].body, { password: "a-new-password" });
});

test("sign-in links return to the current page and never leave the site", () => {
  const { auth } = client();
  assert.equal(auth.signInUrl(), "/login.html?next=%2Ftools%2Fmarket-trends%2Findex.html%3Ftab%3Ddiscover");
  assert.equal(safeNext("https://evil.example"), "/");
  assert.equal(safeNext("//evil.example/x"), "/");
  assert.equal(safeNext("/\\evil.example"), "/");
  assert.equal(safeNext("/tools/changes/"), "/tools/changes/");
  assert.equal(loginPagePath("/tools/restaurant/index.html"), "/login.html");
  assert.equal(loginPagePath("/about.html"), "/login.html");
  assert.equal(loginPagePath("/preview/tools/neighborhood/"), "/preview/login.html");
});

test("toSession fills expires_at from expires_in", () => {
  const session = toSession({ access_token: "a", refresh_token: "r", expires_in: 60 }, NOW);
  assert.equal(session.expires_at, NOW / 1000 + 60);
  assert.equal(toSession({ user: {} }, NOW), null);
});

test("members-only features open when signed in, or when the site has no sign-in", async () => {
  const off = createAuthClient({ url: URL_, key: "", storage: memoryStorage(), fetchImpl: fakeFetch({}) });
  assert.equal(membersUnlocked(off), true);

  const now = Date.now();
  const fetchImpl = fakeFetch({
    "POST /auth/v1/token?password": {
      body: { access_token: "a1", refresh_token: "r1", expires_in: 3600, user: { email: "o@example.com" } },
    },
    "POST /auth/v1/logout": { status: 204 },
  });
  const client = createAuthClient({ url: URL_, key: KEY, storage: memoryStorage(), fetchImpl, now: () => now });
  assert.equal(membersUnlocked(client), false);

  const unlocked = [];
  whenUnlocked(client, (session) => unlocked.push(session?.access_token));
  assert.deepEqual(unlocked, []);
  await client.signIn("o@example.com", "correct-horse");
  assert.equal(membersUnlocked(client), true);
  assert.deepEqual(unlocked, ["a1"]);
  // Runs once only, even after signing out and in again.
  await client.signOut();
  await client.signIn("o@example.com", "correct-horse");
  assert.deepEqual(unlocked, ["a1"]);

  // Already unlocked: runs right away; a cancelled wait never runs.
  const now2 = [];
  whenUnlocked(client, () => now2.push("now"));
  assert.deepEqual(now2, ["now"]);
  await client.signOut();
  const cancelled = [];
  const cancel = whenUnlocked(client, () => cancelled.push("late"));
  cancel();
  await client.signIn("o@example.com", "correct-horse");
  assert.deepEqual(cancelled, []);
});
