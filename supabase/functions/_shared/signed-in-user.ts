// Members-only features (the analytics assistant, the XGBoost risk model) answer only requests
// from a signed-in user. The site sends the user's Supabase Auth access token as
// "Authorization: Bearer <token>"; this asks Supabase Auth who it belongs to.
//
// The functions run with verify_jwt = false so the public actions keep working without a token;
// that is why the check lives here and not in the gateway.

export type SignedInUser = { id: string; email: string | null };

type Environment = { projectUrl: string; apiKey: string };

// A token is checked at most once a minute per function instance.
const CACHE_MS = 60_000;
const MAX_CACHED = 500;
const cache = new Map<string, { user: SignedInUser | null; until: number }>();

export function bearerToken(request: Request): string {
  const header = request.headers.get("authorization") ?? "";
  const match = /^Bearer\s+(\S+)$/i.exec(header.trim());
  return match ? match[1] : "";
}

// Supabase user access tokens are JWTs (three dot-separated parts). Publishable/secret API keys
// (sb_publishable_…, sb_secret_…) are not, and are never a user.
export function looksLikeUserToken(token: string): boolean {
  return /^[\w-]+\.[\w-]+\.[\w-]+$/.test(token);
}

export async function signedInUser(
  request: Request,
  environment: Environment,
  fetchImpl: typeof fetch = fetch,
  now: () => number = Date.now,
): Promise<SignedInUser | null> {
  const token = bearerToken(request);
  if (!token || !looksLikeUserToken(token)) return null;

  const hit = cache.get(token);
  if (hit && hit.until > now()) return hit.user;

  let user: SignedInUser | null = null;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 5_000);
  try {
    const response = await fetchImpl(new URL("/auth/v1/user", environment.projectUrl), {
      headers: { apikey: environment.apiKey, Authorization: `Bearer ${token}` },
      signal: controller.signal,
    });
    if (response.ok) {
      const body = await response.json();
      // The service-role key is a JWT too; Auth answers it without a user id, so it never passes.
      if (body && typeof body.id === "string" && body.id) {
        user = { id: body.id, email: typeof body.email === "string" ? body.email : null };
      }
    } else if (response.status >= 500) {
      // Auth is down: do not cache, so the next request tries again.
      return null;
    }
  } catch {
    return null;
  } finally {
    clearTimeout(timeout);
  }

  if (cache.size >= MAX_CACHED) cache.clear();
  cache.set(token, { user, until: now() + CACHE_MS });
  return user;
}

// The MEMBERS_ONLY function secret: anything but "false" keeps members-only features locked.
export function membersOnly(setting: string | undefined | null): boolean {
  return String(setting ?? "true").trim().toLowerCase() !== "false";
}

export const SIGN_IN_REQUIRED = "Sign in to use this feature. An account is free.";
