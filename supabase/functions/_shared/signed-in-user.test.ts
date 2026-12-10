// deno test supabase/functions/_shared/signed-in-user.test.ts
import { bearerToken, looksLikeUserToken, membersOnly, signedInUser } from "./signed-in-user.ts";

function assertEquals(actual: unknown, expected: unknown) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error(`expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
  }
}

const env = { projectUrl: "https://project.supabase.co", apiKey: "service" };
const USER_JWT = "aaa.bbb.ccc";

function fakeFetch(status: number, body: unknown) {
  const calls: { url: string; headers: Record<string, string> }[] = [];
  const impl = ((url: URL, init: RequestInit) => {
    calls.push({ url: String(url), headers: init.headers as Record<string, string> });
    return Promise.resolve(new Response(JSON.stringify(body), { status }));
  }) as unknown as typeof fetch;
  return { impl, calls };
}

const withToken = (token: string) => new Request("https://f.test/", { headers: { Authorization: `Bearer ${token}` } });

Deno.test("reads the bearer token and accepts only JWT-shaped user tokens", () => {
  assertEquals(bearerToken(withToken(USER_JWT)), USER_JWT);
  assertEquals(bearerToken(new Request("https://f.test/")), "");
  assertEquals(looksLikeUserToken(USER_JWT), true);
  assertEquals(looksLikeUserToken("sb_publishable_abc"), false);
});

Deno.test("MEMBERS_ONLY is on unless set to false", () => {
  assertEquals(membersOnly(undefined), true);
  assertEquals(membersOnly("true"), true);
  assertEquals(membersOnly(" FALSE "), false);
});

Deno.test("a valid token resolves to the user, once a minute per token", async () => {
  const { impl, calls } = fakeFetch(200, { id: "u1", email: "o@example.com" });
  let now = 1_000;
  const user = await signedInUser(withToken("valid.one.token"), env, impl, () => now);
  assertEquals(user, { id: "u1", email: "o@example.com" });
  assertEquals(calls[0].url, "https://project.supabase.co/auth/v1/user");
  assertEquals(calls[0].headers.Authorization, "Bearer valid.one.token");
  await signedInUser(withToken("valid.one.token"), env, impl, () => now);
  assertEquals(calls.length, 1);
  now += 61_000;
  await signedInUser(withToken("valid.one.token"), env, impl, () => now);
  assertEquals(calls.length, 2);
});

Deno.test("no token, an API key, a rejected token or a down Auth service is no user", async () => {
  const ok = fakeFetch(200, { id: "u1" });
  assertEquals(await signedInUser(new Request("https://f.test/"), env, ok.impl), null);
  assertEquals(await signedInUser(withToken("sb_publishable_x"), env, ok.impl), null);
  assertEquals(ok.calls.length, 0);
  assertEquals(await signedInUser(withToken("bad.jwt.token"), env, fakeFetch(401, { msg: "bad" }).impl), null);
  assertEquals(await signedInUser(withToken("svc.role.key"), env, fakeFetch(200, { role: "service_role" }).impl), null);
  const down = fakeFetch(503, {});
  assertEquals(await signedInUser(withToken("down.auth.token"), env, down.impl), null);
  assertEquals(await signedInUser(withToken("down.auth.token"), env, down.impl), null);
  assertEquals(down.calls.length, 2); // not cached
});
