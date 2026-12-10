// Analytics assistant (default model: open-weights gpt-oss-120b on the Groq free tier):
// answers natural-language questions about NYC restaurant inspections
// and neighborhoods with cited sources. The model may only call two tools, a validated
// read-only query over whitelisted service-role views and a keyword search over the
// methodology docs. The model key never leaves this function.

import { runAgent } from "./agent.ts";
import { buildQuery, type BuiltQuery, DATASETS } from "./catalog.ts";
import {
  createModelCaller,
  DEFAULT_BASE_URL,
  DEFAULT_MODEL,
  defaultFallbackModel,
  defaultReasoningEffort,
  LlmError,
} from "./llm.ts";
import { type Corpus, createDocIndex } from "./retrieval.ts";
import corpus from "./corpus.json" with { type: "json" };
import { membersOnly, SIGN_IN_REQUIRED, signedInUser } from "../_shared/signed-in-user.ts";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
};

const jsonHeaders = {
  ...corsHeaders,
  "Cache-Control": "no-store",
  "Content-Type": "application/json; charset=utf-8",
};

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: jsonHeaders });
}

function envNumber(name: string, fallback: number): number {
  const parsed = Number.parseInt(Deno.env.get(name) ?? "", 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

const docs = createDocIndex(corpus as Corpus);

// Best-effort limits per function instance. The provider's own free-tier quota is the hard
// ceiling; these stop one visitor from using all of it.
const limits = {
  perMinute: envNumber("ASSISTANT_PER_IP_PER_MINUTE", 4),
  perDay: envNumber("ASSISTANT_PER_IP_PER_DAY", 40),
  globalPerDay: envNumber("ASSISTANT_GLOBAL_PER_DAY", 400),
};
const visitors = new Map<string, number[]>();
let globalDay = "";
let globalCount = 0;

// Identical first questions (for example the page's sample questions) reuse a recent answer
// instead of spending free-tier quota again.
const answerCache = new Map<string, { at: number; body: Record<string, unknown> }>();
const CACHE_MS = 10 * 60_000;

function cacheKey(question: string, lang: string | null, history: unknown[]): string | null {
  return history.length ? null : `${lang ?? "auto"}|${question.toLowerCase()}`;
}

function cachedAnswer(key: string | null): Record<string, unknown> | null {
  if (!key) return null;
  const hit = answerCache.get(key);
  if (!hit || Date.now() - hit.at > CACHE_MS) return null;
  return { ...hit.body, cached: true };
}

function storeAnswer(key: string | null, body: Record<string, unknown>): void {
  if (!key) return;
  if (answerCache.size > 200) answerCache.delete(answerCache.keys().next().value as string);
  answerCache.set(key, { at: Date.now(), body });
}

function checkRateLimit(ip: string): void {
  const now = Date.now();
  const today = new Date(now).toISOString().slice(0, 10);
  if (today !== globalDay) {
    globalDay = today;
    globalCount = 0;
    visitors.clear();
  }
  if (globalCount >= limits.globalPerDay) {
    throw new ApiError(429, "The assistant reached today's question limit. Try again tomorrow.");
  }
  const stamps = (visitors.get(ip) ?? []).filter((stamp) => now - stamp < 86_400_000);
  if (stamps.length >= limits.perDay) {
    throw new ApiError(429, "You reached today's question limit. Try again tomorrow.");
  }
  if (stamps.filter((stamp) => now - stamp < 60_000).length >= limits.perMinute) {
    throw new ApiError(429, "Too many questions in a minute. Wait a moment and ask again.");
  }
  stamps.push(now);
  visitors.set(ip, stamps);
  globalCount += 1;
}

function clientIp(request: Request): string {
  return (
    request.headers.get("cf-connecting-ip") ??
      request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() ??
      "unknown"
  );
}

function configuration() {
  const apiKey = Deno.env.get("LLM_API_KEY") ?? "";
  const baseUrl = Deno.env.get("LLM_BASE_URL") || DEFAULT_BASE_URL;
  const model = Deno.env.get("LLM_MODEL") || DEFAULT_MODEL;
  // "off" sends no reasoning_effort even to Gemini.
  const effortSetting = Deno.env.get("LLM_REASONING_EFFORT") ?? "";
  const reasoningEffort = effortSetting === "off"
    ? undefined
    : effortSetting || defaultReasoningEffort(baseUrl, model);
  const maxTokens = envNumber("LLM_MAX_TOKENS", 2048);
  // "off" disables the fallback; unset uses gpt-oss-20b for gpt-oss-120b on Groq and
  // gemini-2.5-flash for Gemini.
  const fallbackSetting = Deno.env.get("LLM_FALLBACK_MODEL") ?? "";
  const fallbackModel = fallbackSetting === "off"
    ? undefined
    : fallbackSetting || defaultFallbackModel(baseUrl, model);
  const projectUrl = Deno.env.get("SUPABASE_URL") ?? "";
  const serviceRoleKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
  // A local model server (Ollama, vLLM) may not need a key.
  const keyOptional = /localhost|127\.0\.0\.1|host\.docker\.internal/.test(baseUrl);
  return {
    apiKey,
    baseUrl,
    model,
    reasoningEffort,
    maxTokens,
    fallbackModel,
    projectUrl,
    serviceRoleKey,
    configured: Boolean((apiKey || keyOptional) && projectUrl && serviceRoleKey),
    // Members-only by default. MEMBERS_ONLY=false opens it to everyone (for a copy of the site
    // without Supabase Auth); the per-IP limits then apply.
    requireSignIn: membersOnly(Deno.env.get("MEMBERS_ONLY")),
  };
}

async function fetchRows(
  query: BuiltQuery,
  projectUrl: string,
  serviceRoleKey: string,
): Promise<Array<Record<string, unknown>>> {
  const url = new URL(`/rest/v1/${query.view}`, projectUrl);
  url.search = query.params.toString();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);
  try {
    const response = await fetch(url, {
      headers: {
        apikey: serviceRoleKey,
        Authorization: `Bearer ${serviceRoleKey}`,
        Accept: "application/json",
      },
      signal: controller.signal,
    });
    if (!response.ok) {
      const detail = await response.text().catch(() => "");
      console.error(`Assistant view ${query.view} failed with ${response.status}: ${detail.slice(0, 300)}`);
      throw new Error(response.status === 404 ? "not published yet" : `status ${response.status}`);
    }
    return await response.json() as Array<Record<string, unknown>>;
  } finally {
    clearTimeout(timeout);
  }
}

let versionCache: { at: number; value: Record<string, unknown> | null } | null = null;

async function dataVersion(projectUrl: string, serviceRoleKey: string) {
  if (versionCache && Date.now() - versionCache.at < 5 * 60_000) return versionCache.value;
  try {
    const query = buildQuery({ dataset: "data_version" });
    const rows = await fetchRows(query, projectUrl, serviceRoleKey);
    versionCache = { at: Date.now(), value: rows[0] ?? null };
  } catch {
    versionCache = { at: Date.now(), value: null };
  }
  return versionCache.value;
}

interface AskBody {
  question?: unknown;
  history?: unknown;
  lang?: unknown;
}

function parseBody(body: AskBody) {
  const question = String(body?.question ?? "").normalize("NFKC").replace(/\s+/g, " ").trim();
  if (question.length < 3) throw new ApiError(400, "Ask a question of at least three characters.");
  if (question.length > 500) throw new ApiError(400, "Keep the question under 500 characters.");
  const history = Array.isArray(body?.history)
    ? body.history
      .filter((turn) => turn && (turn.role === "user" || turn.role === "assistant"))
      .slice(-4)
      .map((turn) => ({
        role: turn.role as "user" | "assistant",
        content: String(turn.content ?? "").slice(0, 1200),
      }))
    : [];
  const lang = typeof body?.lang === "string" && /^[a-z]{2}$/.test(body.lang) ? body.lang : null;
  return { question, history, lang };
}

Deno.serve(async (request) => {
  if (request.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });

  const config = configuration();
  try {
    if (request.method === "GET") {
      return jsonResponse({
        configured: config.configured,
        signInRequired: config.requireSignIn,
        model: config.model,
        fallbackModel: config.fallbackModel ?? null,
        provider: new URL(config.baseUrl).hostname,
        datasets: Object.keys(DATASETS),
        documents: docs.size,
      });
    }
    if (request.method !== "POST") throw new ApiError(405, "Use POST to ask a question.");
    if (!config.configured) {
      throw new ApiError(503, "The assistant is not configured yet (missing model key).");
    }

    const user = config.requireSignIn
      ? await signedInUser(request, { projectUrl: config.projectUrl, apiKey: config.serviceRoleKey })
      : null;
    if (config.requireSignIn && !user) throw new ApiError(401, SIGN_IN_REQUIRED);

    const { question, history, lang } = parseBody(await request.json().catch(() => ({})));
    const key = cacheKey(question, lang, history);
    const cached = cachedAnswer(key);
    if (cached) return jsonResponse(cached);
    // Limits count per account when signed in, so people behind one office IP do not share them.
    checkRateLimit(user ? `user:${user.id}` : clientIp(request));

    const started = Date.now();
    const versionPromise = dataVersion(config.projectUrl, config.serviceRoleKey);
    const result = await runAgent({
      question,
      history,
      language: lang,
      docs,
      callModel: createModelCaller({
        baseUrl: config.baseUrl,
        model: config.model,
        apiKey: config.apiKey,
        reasoningEffort: config.reasoningEffort,
        maxTokens: config.maxTokens,
        fallbackModel: config.fallbackModel,
      }),
      runQuery: (query) => fetchRows(query, config.projectUrl, config.serviceRoleKey),
    });

    const body = {
      answer: result.answer,
      sources: result.sources,
      model: config.model,
      dataVersion: await versionPromise,
      toolCalls: result.toolCalls,
      elapsedMs: Date.now() - started,
    };
    if (result.answer) storeAnswer(key, body);
    return jsonResponse(body);
  } catch (error) {
    if (error instanceof ApiError || error instanceof LlmError) {
      return jsonResponse({ error: error.message }, error.status);
    }
    console.error("Assistant request failed", error);
    return jsonResponse({ error: "The assistant could not answer right now." }, 500);
  }
});
