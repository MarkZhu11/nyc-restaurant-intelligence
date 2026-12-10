// Sign-in for the static site, on Supabase Auth (free tier, email + password).
//
// A small fetch client for the Auth REST API (/auth/v1) instead of supabase-js, so the site
// stays buildless. Other tools use the shared instance:
//
//   import { auth } from "../restaurant/lib/auth.mjs";
//   auth.getSession();          // {access_token, refresh_token, expires_at, user} or null
//   await auth.getAccessToken(); // a fresh access token or null (refreshes when near expiry)
//   await auth.authHeaders();    // {apikey, Authorization} for PostgREST / RPC / Storage calls
//   auth.onAuthChange((session) => …); // returns an unsubscribe function
//   auth.signInUrl();            // link to the sign-in page that comes back here afterwards
//
// The UI hides or shows things with this, but the real gate is on the server: RLS policies
// "to authenticated" or an Edge Function that checks the JWT.

import { SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL } from "./auth-config.mjs";

export const SESSION_KEY = "ri-auth-session";
export const MIN_PASSWORD_LENGTH = 8;
// Refresh this many seconds before the access token expires.
const REFRESH_MARGIN_S = 60;

export class AuthError extends Error {
  constructor(message, { code = "", status = 0 } = {}) {
    super(message);
    this.name = "AuthError";
    this.code = code;
    this.status = status;
  }
}

// Plain-language messages for the error codes Supabase Auth returns.
const FRIENDLY = {
  invalid_credentials: "Email or password is wrong.",
  email_not_confirmed: "Please confirm your email first. Check your inbox for the link.",
  user_already_exists: "An account with this email already exists. Sign in instead.",
  email_exists: "An account with this email already exists. Sign in instead.",
  weak_password: `Choose a longer password (at least ${MIN_PASSWORD_LENGTH} characters).`,
  over_email_send_rate_limit: "Too many emails were sent. Please try again in an hour.",
  over_request_rate_limit: "Too many attempts. Please wait a minute and try again.",
  signup_disabled: "New accounts are closed for now.",
  email_address_invalid: "That email address does not look right.",
  otp_expired: "This link has expired. Ask for a new one.",
  same_password: "The new password must be different from the old one.",
  not_configured: "Sign-in is not set up on this site yet.",
  network: "Could not reach the sign-in service. Check your connection and try again.",
};

export function friendlyMessage(error) {
  if (error instanceof AuthError && FRIENDLY[error.code]) return FRIENDLY[error.code];
  return error?.message || "Something went wrong. Please try again.";
}

export function validateCredentials(email, password) {
  const trimmed = String(email ?? "").trim();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
    throw new AuthError(FRIENDLY.email_address_invalid, { code: "email_address_invalid" });
  }
  if (password !== undefined && String(password).length < MIN_PASSWORD_LENGTH) {
    throw new AuthError(FRIENDLY.weak_password, { code: "weak_password" });
  }
  return trimmed;
}

// Turn a token response into the session we keep. expires_at is in seconds, like Supabase.
export function toSession(body, nowMs) {
  if (!body?.access_token || !body?.refresh_token) return null;
  const expiresAt =
    Number(body.expires_at) || Math.floor(nowMs / 1000) + (Number(body.expires_in) || 3600);
  return {
    access_token: body.access_token,
    refresh_token: body.refresh_token,
    expires_at: expiresAt,
    user: body.user ?? null,
  };
}

// Links in Supabase emails (confirm signup, reset password) come back with the session or the
// error in the URL hash: #access_token=…&refresh_token=…&type=recovery
export function parseRedirectHash(hash) {
  const params = new URLSearchParams(String(hash ?? "").replace(/^#/, ""));
  if (params.get("error") || params.get("error_code")) {
    return {
      error: new AuthError(params.get("error_description") || "The link did not work.", {
        code: params.get("error_code") || params.get("error") || "",
      }),
    };
  }
  if (!params.get("access_token")) return null;
  return {
    type: params.get("type") || "",
    tokens: {
      access_token: params.get("access_token"),
      refresh_token: params.get("refresh_token"),
      expires_at: params.get("expires_at"),
      expires_in: params.get("expires_in"),
    },
  };
}

// Only same-site paths are allowed as the place to return to after sign-in.
export function safeNext(next, fallback = "/") {
  const value = String(next ?? "");
  if (!value.startsWith("/") || value.startsWith("//") || value.includes("\\")) return fallback;
  return value;
}

function defaultStorage() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

export function createAuthClient({
  url = SUPABASE_URL,
  key = SUPABASE_PUBLISHABLE_KEY,
  storage = defaultStorage(),
  fetchImpl = (...args) => globalThis.fetch(...args),
  now = () => Date.now(),
  location = globalThis.location,
} = {}) {
  const base = String(url || "").replace(/\/$/, "");
  const configured = Boolean(base && key);
  const listeners = new Set();
  let session = null;
  let refreshing = null;

  function read() {
    try {
      const raw = storage?.getItem(SESSION_KEY);
      const parsed = raw ? JSON.parse(raw) : null;
      return parsed?.access_token && parsed?.refresh_token ? parsed : null;
    } catch {
      return null;
    }
  }

  function write(next) {
    try {
      if (next) storage?.setItem(SESSION_KEY, JSON.stringify(next));
      else storage?.removeItem(SESSION_KEY);
    } catch {
      // private mode: the session lasts for this page only
    }
  }

  function emit() {
    for (const listener of listeners) {
      try {
        listener(session);
      } catch (error) {
        console.error(error);
      }
    }
  }

  function setSession(next) {
    session = next;
    write(next);
    emit();
    return next;
  }

  async function request(path, { method = "POST", body, token, query } = {}) {
    if (!configured) throw new AuthError(FRIENDLY.not_configured, { code: "not_configured" });
    const target = new URL(`${base}/auth/v1/${path}`);
    for (const [name, value] of Object.entries(query ?? {})) {
      if (value) target.searchParams.set(name, value);
    }
    const headers = { apikey: key, "Content-Type": "application/json" };
    if (token) headers.Authorization = `Bearer ${token}`;
    let response;
    try {
      response = await fetchImpl(target.toString(), {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new AuthError(FRIENDLY.network, { code: "network" });
    }
    const text = await response.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
    if (!response.ok) {
      const code = data?.error_code || data?.code || data?.error || "";
      const message =
        data?.msg || data?.message || data?.error_description || `Request failed (${response.status})`;
      throw new AuthError(message, { code: String(code), status: response.status });
    }
    return data;
  }

  function redirectTo(path) {
    if (!location?.origin) return undefined;
    return new URL(path, location.origin).toString();
  }

  async function refresh() {
    const current = session ?? read();
    if (!current) return null;
    if (!refreshing) {
      refreshing = request("token", {
        query: { grant_type: "refresh_token" },
        body: { refresh_token: current.refresh_token },
      })
        .then((body) => setSession(toSession(body, now())))
        .catch((error) => {
          // A rejected refresh token means the session is over; a network error does not.
          if (error.code !== "network") setSession(null);
          throw error;
        })
        .finally(() => {
          refreshing = null;
        });
    }
    return refreshing;
  }

  session = configured ? read() : null;

  const client = {
    configured,

    getSession() {
      return session;
    },

    isSignedIn() {
      return Boolean(session);
    },

    getUser() {
      return session?.user ?? null;
    },

    onAuthChange(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },

    async getAccessToken() {
      if (!session) return null;
      if (session.expires_at - REFRESH_MARGIN_S > now() / 1000) return session.access_token;
      try {
        return (await refresh())?.access_token ?? null;
      } catch {
        return null;
      }
    },

    async authHeaders() {
      const token = await client.getAccessToken();
      if (!token) return null;
      return { apikey: key, Authorization: `Bearer ${token}` };
    },

    async signIn(email, password) {
      const cleanEmail = validateCredentials(email);
      const body = await request("token", {
        query: { grant_type: "password" },
        body: { email: cleanEmail, password: String(password ?? "") },
      });
      return setSession(toSession(body, now()));
    },

    // Returns {session} when the project lets people in right away, or {needsConfirmation}
    // when Supabase sent a confirmation email first.
    async signUp(email, password, { redirectPath = "/login.html" } = {}) {
      const cleanEmail = validateCredentials(email, password);
      const body = await request("signup", {
        query: { redirect_to: redirectTo(redirectPath) },
        body: { email: cleanEmail, password: String(password) },
      });
      const next = toSession(body, now());
      if (next) return { session: setSession(next), needsConfirmation: false };
      // Supabase answers an existing, confirmed email with a user that has no identities.
      if (Array.isArray(body?.identities) && body.identities.length === 0) {
        throw new AuthError(FRIENDLY.user_already_exists, { code: "user_already_exists" });
      }
      return { session: null, needsConfirmation: true };
    },

    async signOut() {
      const token = session?.access_token;
      setSession(null);
      if (!token || !configured) return;
      try {
        await request("logout", { query: { scope: "local" }, token });
      } catch {
        // the local session is gone either way
      }
    },

    async sendPasswordReset(email, { redirectPath = "/login.html?mode=update" } = {}) {
      const cleanEmail = validateCredentials(email);
      await request("recover", {
        query: { redirect_to: redirectTo(redirectPath) },
        body: { email: cleanEmail },
      });
    },

    async updatePassword(password) {
      if (String(password ?? "").length < MIN_PASSWORD_LENGTH) {
        throw new AuthError(FRIENDLY.weak_password, { code: "weak_password" });
      }
      const token = await client.getAccessToken();
      if (!token) throw new AuthError("Please sign in again.", { code: "no_session" });
      const user = await request("user", { method: "PUT", token, body: { password } });
      return setSession({ ...session, user: user ?? session.user });
    },

    // Finish a sign-in that arrived through an email link. Returns {type} or {error} or null.
    async completeRedirect(hash = location?.hash) {
      const parsed = parseRedirectHash(hash);
      if (!parsed) return null;
      if (parsed.error) return { error: parsed.error };
      const next = toSession(parsed.tokens, now());
      if (!next) return null;
      session = next;
      try {
        next.user = await request("user", { method: "GET", token: next.access_token });
      } catch {
        // keep the session; the user record is only for display
      }
      setSession(next);
      return { type: parsed.type };
    },

    // Pick up a sign-in or sign-out made in another tab.
    syncFromStorage() {
      const stored = configured ? read() : null;
      if (stored?.access_token === session?.access_token) return;
      session = stored;
      emit();
    },

    signInUrl(returnTo) {
      const here = location ? `${location.pathname}${location.search}` : "/";
      const next = safeNext(returnTo ?? here);
      const root = loginPagePath(location?.pathname);
      return `${root}?next=${encodeURIComponent(next)}`;
    },

    refresh,
  };
  return client;
}

// login.html sits at the site root. Pages live at / or /tools/<tool>/, so the root is the part
// of the path before /tools/ (this also works when the site is served from a sub-path).
export function loginPagePath(pathname = "/") {
  const path = String(pathname || "/");
  const index = path.indexOf("/tools/");
  const root = index >= 0 ? path.slice(0, index + 1) : path.replace(/[^/]*$/, "");
  return `${root || "/"}login.html`;
}

// Members-only features (neighborhood opportunity, the AI assistant, PDF export, the XGBoost
// risk model) are open to signed-in users, and also when sign-in is not set up on the site at
// all (no publishable key), so a copy of the site without Supabase Auth loses nothing.
export function membersUnlocked(client) {
  return !client.configured || client.isSignedIn();
}

// Run `callback` once, as soon as members-only features are unlocked (now, or after sign-in).
// Returns a function that cancels the wait.
export function whenUnlocked(client, callback) {
  if (membersUnlocked(client)) {
    callback(client.getSession());
    return () => {};
  }
  let done = false;
  const stop = client.onAuthChange((session) => {
    if (done || !membersUnlocked(client)) return;
    done = true;
    stop();
    callback(session);
  });
  return () => {
    done = true;
    stop();
  };
}

export const auth = createAuthClient();

if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === SESSION_KEY) auth.syncFromStorage();
  });
}
