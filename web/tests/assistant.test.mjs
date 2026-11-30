import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// The Edge Function modules are plain TypeScript without Deno APIs, so Node's type stripping
// runs them directly.
import {
  buildQuery,
  compactRows,
  describeQuery,
  QueryError,
} from "../../supabase/functions/analytics-assistant/catalog.ts";
import { createDocIndex, tokenize } from "../../supabase/functions/analytics-assistant/retrieval.ts";
import { finalizeAnswer, runAgent, systemPrompt } from "../../supabase/functions/analytics-assistant/agent.ts";
import {
  createModelCaller,
  DEFAULT_BASE_URL,
  DEFAULT_MODEL,
  defaultFallbackModel,
  defaultReasoningEffort,
  flattenToolMessages,
  LlmError,
  providerMessage,
} from "../../supabase/functions/analytics-assistant/llm.ts";
import {
  functionUrl,
  pickLanguage,
  plainExcerpt,
  renderAnswerHtml,
  rowsTable,
  toMarkdownReport,
} from "../../sites/market-trend-dashboard/assistant/lib/assistant.mjs";

const corpus = JSON.parse(
  readFileSync(new URL("../../supabase/functions/analytics-assistant/corpus.json", import.meta.url)),
);

test("buildQuery turns a whitelisted spec into PostgREST parameters", () => {
  const query = buildQuery({
    dataset: "restaurant_risk",
    filters: [
      { column: "nta_code", op: "eq", value: "mn0302" },
      { column: "risk_band", op: "in", value: ["high", "elevated"] },
      { column: "risk_score", op: "gte", value: "60" },
    ],
    order_by: "risk_score",
    direction: "desc",
    limit: 99,
  });
  assert.equal(query.view, "api_restaurant_risk_profile");
  assert.equal(query.params.get("nta_code"), "eq.MN0302");
  assert.equal(query.params.get("risk_band"), 'in.("high","elevated")');
  assert.equal(query.params.get("risk_score"), "gte.60");
  assert.equal(query.params.get("order"), "risk_score.desc.nullslast");
  assert.equal(query.params.get("limit"), "15");
  assert.ok(query.params.get("select").split(",").includes("risk_band"));
  assert.equal(
    describeQuery(query),
    "restaurant_risk, where nta_code = MN0302 and risk_band in high / elevated and risk_score ≥ 60, sorted by risk_score desc, up to 15 rows",
  );
});

test("name search lower-cases the fragment and uses ilike", () => {
  const query = buildQuery({
    dataset: "restaurants",
    filters: [{ column: "dba_search", op: "contains", value: "Katz's" }],
  });
  assert.equal(query.params.get("dba_search"), "ilike.*katz's*");
});

test("buildQuery refuses anything outside the catalog", () => {
  const cases = [
    { dataset: "restaurants; drop table", filters: [] },
    { dataset: "restaurant_risk", filters: [{ column: "password", op: "eq", value: "x" }] },
    { dataset: "restaurant_risk", filters: [{ column: "boro", op: "eq", value: "Queens),or(1.eq.1" }] },
    { dataset: "restaurant_risk", filters: [{ column: "boro", op: "like", value: "Queens" }] },
    { dataset: "restaurant_risk", filters: [{ column: "risk_score", op: "gt", value: "high" }] },
    { dataset: "restaurant_risk", filters: [{ column: "boro", op: "gt", value: "Queens" }] },
    { dataset: "restaurant_risk", order_by: "camis; delete" },
    { dataset: "inspection_history", filters: [] },
  ];
  for (const spec of cases) {
    assert.throws(() => buildQuery(spec), QueryError, JSON.stringify(spec));
  }
});

test("requested columns are limited to the catalog", () => {
  const query = buildQuery({ dataset: "neighborhood_risk", columns: ["nta_name", "secret", "nta_code"] });
  assert.equal(query.params.get("select"), "nta_name,nta_code");
});

test("compactRows rounds numbers and stops at the size budget", () => {
  const rows = Array.from({ length: 50 }, (_, index) => ({ id: index, value: 1 / 3, text: "x".repeat(200) }));
  const result = compactRows(rows, 2000);
  assert.ok(result.truncated);
  assert.ok(result.rows.length < 50);
  assert.equal(result.rows[0].value, 0.333);
  assert.ok(result.rows[0].text.endsWith("…"));
});

test("tokenize splits CJK into character pairs and drops stopwords", () => {
  assert.deepEqual(tokenize("What is the 风险分数?"), ["风险", "险分", "分数"]);
});

test("doc search finds grading rules in English and methodology in Chinese", () => {
  const index = createDocIndex(corpus);
  assert.equal(index.search("Grade Pending card OATH")[0].chunk.heading, "Grade Pending");
  assert.match(index.search("风险分数 公式 权重")[0].chunk.path, /risk_score_methodology/);
  assert.equal(index.search("   ").length, 0);
});

function scriptedModel(replies) {
  const calls = [];
  const callModel = async (messages, options) => {
    calls.push({ messages: structuredClone(messages), options });
    const next = replies.shift();
    if (!next) throw new Error("no scripted reply left");
    return next;
  };
  return { callModel, calls };
}

const toolCall = (id, name, args) => ({
  id,
  type: "function",
  function: { name, arguments: JSON.stringify(args) },
});

test("runAgent queries data, searches docs and keeps only real citations", async () => {
  const { callModel, calls } = scriptedModel([
    {
      role: "assistant",
      content: null,
      tool_calls: [
        toolCall("a", "query_data", {
          dataset: "neighborhood_risk",
          filters: [{ column: "nta_name", op: "contains", value: "Flushing" }],
        }),
        toolCall("b", "search_docs", { query: "expected C range rate" }),
      ],
    },
    {
      role: "assistant",
      content: "Flushing ranks 12th with 31% high or elevated [Q1]. The rate is back-tested [D1] [Q7].",
    },
  ]);
  const seen = [];
  const result = await runAgent({
    question: "How risky is Flushing?",
    language: "en",
    callModel,
    docs: createDocIndex(corpus),
    runQuery: async (query) => {
      seen.push(query);
      return [{ nta_code: "QN0703", nta_name: "Flushing-Willets Point", high_or_elevated_share: 0.3124, nta_risk_rank: 12 }];
    },
  });
  assert.equal(seen[0].params.get("nta_name"), "ilike.*Flushing*");
  assert.equal(result.answer, "Flushing ranks 12th with 31% high or elevated [Q1]. The rate is back-tested [D1].");
  const q1 = result.sources.find((source) => source.id === "Q1");
  assert.equal(q1.cited, true);
  assert.equal(q1.rowCount, 1);
  assert.ok(result.sources.some((source) => source.type === "doc" && source.id === "D1" && source.cited));
  assert.ok(result.sources.filter((source) => source.type === "doc").length >= 2);
  // The tool results reached the model with their source ids.
  const toolMessages = calls[1].messages.filter((message) => message.role === "tool");
  assert.match(toolMessages[0].content, /"source":"Q1"/);
  assert.match(toolMessages[1].content, /^\[D1\]/);
  assert.match(calls[0].messages[0].content, /Reply in English/);
});

test("runAgent reports query errors to the model without creating a source", async () => {
  const { callModel, calls } = scriptedModel([
    { role: "assistant", content: null, tool_calls: [toolCall("a", "query_data", { dataset: "secrets" })] },
    { role: "assistant", content: "I cannot find that dataset." },
  ]);
  const result = await runAgent({
    question: "show secrets",
    callModel,
    docs: createDocIndex(corpus),
    runQuery: async () => {
      throw new Error("should not run");
    },
  });
  assert.equal(result.sources.length, 0);
  assert.match(calls[1].messages.at(-1).content, /Unknown dataset/);
});

test("runAgent forces a final answer when the round budget runs out", async () => {
  const loop = { role: "assistant", content: null, tool_calls: [toolCall("a", "search_docs", { query: "grade" })] };
  const { callModel, calls } = scriptedModel([loop, loop, { role: "assistant", content: "Grades follow points [D1]." }]);
  const result = await runAgent({
    question: "grades?",
    callModel,
    docs: createDocIndex(corpus),
    runQuery: async () => [],
    maxRounds: 2,
  });
  assert.equal(result.answer, "Grades follow points [D1].");
  assert.equal(calls.at(-1).options.toolChoice, "none");
  assert.equal(result.rounds, 3);
});

test("finalizeAnswer drops invented ids and tidies spacing", () => {
  const { answer, sources } = finalizeAnswer("A [Q2]. B [Q1] .", [{ id: "Q1", type: "query" }]);
  assert.equal(answer, "A. B [Q1].");
  assert.equal(sources[0].cited, true);
});

test("systemPrompt follows the visitor's language choice", () => {
  assert.match(systemPrompt("zh"), /Reply in Simplified Chinese/);
  assert.match(systemPrompt(null), /same language as the question/);
});

test("model caller retries a malformed tool call and maps quota errors", async () => {
  const responses = [
    { status: 400, body: { error: { code: "tool_use_failed" } } },
    {
      status: 200,
      body: { choices: [{ message: { content: null, tool_calls: [{ id: "x", function: { name: "search_docs", arguments: { query: "a" } } }] } }] },
    },
    { status: 429, body: {} },
  ];
  const requests = [];
  const fakeFetch = async (url, init) => {
    requests.push({ url, body: JSON.parse(init.body), auth: init.headers.Authorization });
    const next = responses.shift();
    return { status: next.status, json: async () => next.body };
  };
  const call = createModelCaller({ baseUrl: "https://api.example.test/v1/", model: "m", apiKey: "k" }, fakeFetch);
  const reply = await call([{ role: "user", content: "hi" }], { tools: [], toolChoice: "auto" });
  assert.equal(requests.length, 2);
  assert.equal(requests[0].url, "https://api.example.test/v1/chat/completions");
  assert.equal(requests[0].auth, "Bearer k");
  assert.equal(reply.tool_calls[0].function.arguments, '{"query":"a"}');
  await assert.rejects(
    call([{ role: "user", content: "hi" }], { tools: [], toolChoice: "auto" }),
    (error) => error instanceof LlmError && error.status === 429,
  );
});

test("renderAnswerHtml escapes text, links known citations and builds lists", () => {
  const html = renderAnswerHtml(
    "**Top** <script>x</script> [Q1] [Q5]\n- one [D1]\n- two",
    [{ id: "Q1" }, { id: "D1" }],
    { idPrefix: "t1-" },
  );
  assert.ok(!html.includes("<script>"));
  assert.match(html, /<strong>Top<\/strong>/);
  assert.match(html, /href="#t1-src-Q1"/);
  assert.ok(!html.includes("Q5"));
  assert.match(html, /<ul><li>one <a class="cite cite-doc"/);
});

test("rowsTable and the Markdown report summarise query sources", () => {
  const rows = Array.from({ length: 10 }, (_, index) => ({ nta_name: `N${index}`, share: 0.31234, rank: index + 1 }));
  const table = rowsTable(rows, { maxRows: 3 });
  assert.deepEqual(table.columns, ["nta_name", "share", "rank"]);
  assert.deepEqual(table.rows[0], ["N0", "0.312", "1"]);
  assert.equal(table.hiddenRows, 7);

  const report = toMarkdownReport({
    question: "Q?",
    answer: "Answer [Q1]",
    sources: [
      { id: "Q1", type: "query", description: "neighborhood_risk, up to 15 rows", rowCount: 10, rows, cited: true },
      { id: "D1", type: "doc", title: "Guide", heading: "Grades", path: "docs/g.md", cited: false },
    ],
    model: "llama",
    askedAt: "2026-11-29T00:00:00Z",
    dataVersion: "20261129T041553Z",
  });
  assert.match(report, /\*\*Question:\*\* Q\?/);
  assert.match(report, /\[Q1\]\*\* Data query: neighborhood_risk/);
  assert.ok(!report.includes("[D1]"), "uncited sources are left out when some are cited");
  assert.match(report, /data snapshot 20261129T041553Z/);
});

test("functionUrl and pickLanguage", () => {
  assert.equal(functionUrl({ supabaseUrl: "https://x.supabase.co/" }), "https://x.supabase.co/functions/v1/analytics-assistant");
  assert.equal(functionUrl({}), "");
  assert.equal(pickLanguage({ getItem: () => "ja" }, "en-US"), "ja");
  assert.equal(pickLanguage({ getItem: () => null }, "zh-CN"), "zh");
  assert.equal(pickLanguage(null, ""), null);
});

test("plainExcerpt flattens Markdown tables and emphasis", () => {
  assert.equal(
    plainExcerpt("| Value | Meaning | |---|---| | `Z` | **Grade Pending** |"),
    "Value · Meaning / Z · Grade Pending",
  );
});

function fakeProvider(responses) {
  const requests = [];
  const fetchImpl = async (url, init) => {
    requests.push({ url, body: JSON.parse(init.body) });
    const next = responses.shift();
    return { status: next.status, json: async () => next.body };
  };
  return { requests, fetchImpl };
}

const GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/";

test("defaults target gpt-oss on the Groq free tier; reasoning models get low effort", async () => {
  assert.equal(DEFAULT_BASE_URL, "https://api.groq.com/openai/v1");
  assert.equal(DEFAULT_MODEL, "openai/gpt-oss-120b");
  assert.equal(defaultReasoningEffort(DEFAULT_BASE_URL, DEFAULT_MODEL), "low");
  assert.equal(defaultReasoningEffort(DEFAULT_BASE_URL, "qwen/qwen3.8-27b"), undefined);
  assert.equal(defaultReasoningEffort(GEMINI_URL), "low");
  assert.equal(defaultFallbackModel(DEFAULT_BASE_URL, DEFAULT_MODEL), "openai/gpt-oss-20b");
  assert.equal(defaultFallbackModel(DEFAULT_BASE_URL, "openai/gpt-oss-20b"), undefined);

  const { requests, fetchImpl } = fakeProvider([
    {
      status: 200,
      body: {
        choices: [{
          message: {
            content: "",
            tool_calls: [{
              id: "",
              type: "function",
              function: { name: "search_docs", arguments: '{"query":"grade"}' },
              extra_content: { google: { thought_signature: "sig-1" } },
            }],
          },
        }],
      },
    },
  ]);
  const call = createModelCaller(
    { baseUrl: GEMINI_URL, model: "gemini-3.8-flash", apiKey: "k", reasoningEffort: "low" },
    fetchImpl,
  );
  const reply = await call([{ role: "user", content: "hi" }], { tools: [{}], toolChoice: "auto" });
  assert.equal(requests[0].url, "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions");
  assert.equal(requests[0].body.reasoning_effort, "low");
  assert.equal(requests[0].body.max_tokens, 2048);
  // The thought signature travels back with the call on the next turn.
  assert.deepEqual(reply.tool_calls[0].extra_content, { google: { thought_signature: "sig-1" } });
  assert.equal(reply.tool_calls[0].id, "call_0");
});

test("a rejected tool_choice none falls back to a plain-text transcript", async () => {
  const { requests, fetchImpl } = fakeProvider([
    { status: 400, body: { error: { message: "tool_choice none is not supported" } } },
    { status: 200, body: { choices: [{ message: { content: "Done [D1]." } }] } },
  ]);
  const call = createModelCaller({ baseUrl: DEFAULT_BASE_URL, model: "m", apiKey: "k" }, fetchImpl);
  const messages = [
    { role: "user", content: "q" },
    { role: "assistant", content: null, tool_calls: [{ id: "a", type: "function", function: { name: "search_docs", arguments: "{}" } }] },
    { role: "tool", tool_call_id: "a", content: "[D1] passage" },
  ];
  const reply = await call(messages, { tools: [{}], toolChoice: "none" });
  assert.equal(reply.content, "Done [D1].");
  assert.equal(requests[1].body.tools, undefined);
  assert.equal(requests[1].body.tool_choice, undefined);
  assert.deepEqual(
    requests[1].body.messages.map((message) => message.role),
    ["user", "assistant", "user"],
  );
  assert.deepEqual(flattenToolMessages(messages)[2], { role: "user", content: "Tool result:\n[D1] passage" });
});

test("Gemini's invalid-key 400 is reported as a configuration problem", async () => {
  const { fetchImpl } = fakeProvider([
    { status: 400, body: [{ error: { code: 400, message: "API key not valid. Please pass a valid API key.", status: "INVALID_ARGUMENT" } }] },
  ]);
  const call = createModelCaller({ baseUrl: DEFAULT_BASE_URL, model: "m", apiKey: "bad" }, fetchImpl);
  await assert.rejects(
    call([{ role: "user", content: "q" }], { tools: [], toolChoice: "auto" }),
    (error) => error instanceof LlmError && error.status === 503,
  );
});

test("provider errors surface a short reason and a missing model is named", async () => {
  assert.equal(
    providerMessage([{ error: { message: "Bad  value for key AIzaSyXYZ_123 in\nfield" } }]),
    "Bad value for key [key] in field",
  );
  assert.equal(providerMessage({}), "no details");
  const { fetchImpl } = fakeProvider([
    { status: 404, body: [{ error: { message: "models/x is not found" } }] },
    { status: 418, body: { error: { message: "Teapot" } } },
  ]);
  const call = createModelCaller({ baseUrl: DEFAULT_BASE_URL, model: "gemini-x", apiKey: "k" }, fetchImpl);
  await assert.rejects(call([{ role: "user", content: "q" }], { tools: [], toolChoice: "auto" }), /gemini-x is not available/);
  await assert.rejects(call([{ role: "user", content: "q" }], { tools: [], toolChoice: "auto" }), /418: Teapot/);
});

test("an overloaded Gemini model is retried, then the fallback model takes over and stays", async () => {
  assert.equal(defaultFallbackModel(GEMINI_URL, "gemini-3.8-flash"), "gemini-2.5-flash");
  assert.equal(defaultFallbackModel(GEMINI_URL, "gemini-2.5-flash"), undefined);

  const busy = { status: 503, body: [{ error: { message: "This model is currently experiencing high demand." } }] };
  const ok = { status: 200, body: { choices: [{ message: { content: "ok" } }] } };
  const { requests, fetchImpl } = fakeProvider([busy, busy, ok, ok]);
  const call = createModelCaller(
    { baseUrl: GEMINI_URL, model: "gemini-3.8-flash", apiKey: "k", fallbackModel: "gemini-2.5-flash", retryDelayMs: 0 },
    fetchImpl,
  );
  assert.equal((await call([{ role: "user", content: "q" }], { tools: [], toolChoice: "auto" })).content, "ok");
  assert.deepEqual(requests.map((request) => request.body.model), ["gemini-3.8-flash", "gemini-3.8-flash", "gemini-2.5-flash"]);
  await call([{ role: "user", content: "q" }], { tools: [], toolChoice: "auto" });
  assert.equal(requests.at(-1).body.model, "gemini-2.5-flash");
});

test("a model that stays overloaded returns a clear busy error", async () => {
  const busy = { status: 503, body: {} };
  const { fetchImpl } = fakeProvider([busy, busy]);
  const call = createModelCaller({ baseUrl: DEFAULT_BASE_URL, model: "m", apiKey: "k", retryDelayMs: 0 }, fetchImpl);
  await assert.rejects(
    call([{ role: "user", content: "q" }], { tools: [], toolChoice: "auto" }),
    (error) => error instanceof LlmError && error.status === 503 && /overloaded/.test(error.message),
  );
});

test("a rate-limited model switches to the configured fallback without waiting", async () => {
  const { requests, fetchImpl } = fakeProvider([
    { status: 429, body: { error: { message: "Rate limit reached for model" } } },
    { status: 200, body: { choices: [{ message: { content: "ok" } }] } },
  ]);
  const call = createModelCaller(
    { baseUrl: DEFAULT_BASE_URL, model: DEFAULT_MODEL, apiKey: "k", fallbackModel: "small-model", retryDelayMs: 0 },
    fetchImpl,
  );
  assert.equal((await call([{ role: "user", content: "q" }], { tools: [], toolChoice: "auto" })).content, "ok");
  assert.deepEqual(requests.map((request) => request.body.model), [DEFAULT_MODEL, "small-model"]);
});
