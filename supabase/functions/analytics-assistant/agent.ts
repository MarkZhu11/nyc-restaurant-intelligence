// Tool-calling loop for the analytics assistant. Pure: the model call and the data fetch are
// injected, so the same loop runs against any OpenAI-compatible provider and in unit tests.

import {
  buildQuery,
  type BuiltQuery,
  catalogPrompt,
  compactRows,
  DATASETS,
  describeQuery,
  FILTER_OPS,
  type FilterSpec,
  QueryError,
} from "./catalog.ts";
import { type DocIndex, excerpt } from "./retrieval.ts";

export interface ToolCall {
  id: string;
  type: "function";
  function: { name: string; arguments: string };
  // Provider-specific data that must be sent back unchanged with the call (for example
  // Gemini's thought signature on Gemini 3 models).
  extra_content?: unknown;
}

export interface ChatMessage {
  role: "system" | "user" | "assistant" | "tool";
  content: string | null;
  tool_calls?: ToolCall[];
  tool_call_id?: string;
}

export type CallModel = (
  messages: ChatMessage[],
  options: { tools: unknown[]; toolChoice: "auto" | "none" },
) => Promise<ChatMessage>;

export type RunQuery = (query: BuiltQuery) => Promise<Array<Record<string, unknown>>>;

export interface QuerySource {
  id: string;
  type: "query";
  dataset: string;
  description: string;
  rowCount: number;
  rows: Array<Record<string, unknown>>;
  cited: boolean;
}

export interface DocSource {
  id: string;
  type: "doc";
  path: string;
  title: string;
  heading: string;
  excerpt: string;
  cited: boolean;
}

export type Source = QuerySource | DocSource;

export interface AgentResult {
  answer: string;
  sources: Source[];
  toolCalls: number;
  rounds: number;
}

export const LANGUAGE_NAMES: Record<string, string> = {
  en: "English",
  zh: "Simplified Chinese",
  es: "Spanish",
  ja: "Japanese",
  ko: "Korean",
  it: "Italian",
  bn: "Bengali",
};

export const TOOLS = [
  {
    type: "function",
    function: {
      name: "query_data",
      description:
        "Read rows from one whitelisted dataset of the latest published snapshot. Read-only; " +
        "returns at most 15 rows. Each result has a source id like Q1 to cite.",
      parameters: {
        type: "object",
        properties: {
          dataset: { type: "string", enum: Object.keys(DATASETS) },
          filters: {
            type: "array",
            items: {
              type: "object",
              properties: {
                column: { type: "string" },
                op: { type: "string", enum: [...FILTER_OPS] },
                value: { type: "string", description: "Single value (numbers as text)." },
                values: {
                  type: "array",
                  items: { type: "string" },
                  description: "Only for op in.",
                },
              },
              required: ["column", "op"],
            },
          },
          order_by: { type: "string" },
          direction: { type: "string", enum: ["asc", "desc"] },
          limit: { type: "integer", minimum: 1, maximum: 15 },
          columns: {
            type: "array",
            items: { type: "string" },
            description: "Optional subset of columns to return.",
          },
        },
        required: ["dataset"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "search_docs",
      description:
        "Search the methodology docs and NYC inspection grading guide (English and Chinese). " +
        "Use for definitions, how scores are built, limits and inspection rules. English " +
        "keywords work best. Each passage has a source id like D1 to cite.",
      parameters: {
        type: "object",
        properties: { query: { type: "string" } },
        required: ["query"],
      },
    },
  },
];

export function systemPrompt(language: string | null): string {
  const reply = language && LANGUAGE_NAMES[language]
    ? LANGUAGE_NAMES[language]
    : "the same language as the question";
  return [
    "You are the analytics assistant of NYC Restaurant Intelligence, a site built on NYC",
    "DOHMH restaurant inspection open data, 2020 NTAs (neighborhoods), ACS and 311 data.",
    "Rules:",
    "1. Use query_data for every number, ranking, restaurant or neighborhood fact, and",
    "search_docs for definitions, methodology and inspection rules. Never answer from memory.",
    "2. For a restaurant name, first query restaurants with dba_search contains a lowercase",
    "fragment, then use its camis. For a neighborhood name, query neighborhood_risk with",
    "nta_name contains a fragment to get its nta_code. Boroughs: Manhattan, Brooklyn, Queens,",
    "Bronx, Staten Island (restaurant_risk.boro).",
    "3. Put source ids from tool results, such as [Q1] or [D2], after each factual sentence.",
    "Never invent ids. Do not show raw JSON.",
    "4. If the datasets cannot answer, say what is missing. There are no city-wide",
    "aggregates beyond the listed datasets.",
    "5. The risk score ranks inspection priority from past inspections. It is back-tested",
    "triage, not a prediction for one inspection and not a food-safety rating: never call a",
    "restaurant safe or unsafe. Neighborhood opportunity uses supply and demand proxies,",
    "not proven demand. Lower inspection scores are better (A 0-13, B 14-27, C 28+).",
    `6. Reply in ${reply}, under 220 words, in short paragraphs or a short list.`,
    "Datasets:",
    catalogPrompt(),
  ].join("\n");
}

interface QueryArguments {
  dataset?: string;
  filters?: Array<{ column?: string; op?: string; value?: unknown; values?: unknown[] }>;
  order_by?: string;
  direction?: string;
  limit?: number | string;
  columns?: string[];
}

function toFilters(raw: QueryArguments["filters"]): FilterSpec[] {
  if (!Array.isArray(raw)) return [];
  return raw.map((filter) => {
    const op = String(filter?.op ?? "eq") as FilterSpec["op"];
    const value = op === "in"
      ? (Array.isArray(filter?.values) ? filter.values : String(filter?.value ?? "").split("|"))
        .map((item) => String(item))
      : (filter?.value as FilterSpec["value"]);
    return { column: String(filter?.column ?? ""), op, value };
  });
}

function parseArguments(text: string): Record<string, unknown> {
  try {
    const parsed = JSON.parse(text || "{}");
    return parsed && typeof parsed === "object" ? parsed as Record<string, unknown> : {};
  } catch {
    return {};
  }
}

const CITATION = /\[(Q|D)(\d+)\]/g;

export function finalizeAnswer(answer: string, sources: Source[]): { answer: string; sources: Source[] } {
  const known = new Set(sources.map((source) => source.id));
  const cited = new Set<string>();
  const cleaned = String(answer ?? "")
    .replace(CITATION, (match, kind: string, number: string) => {
      const id = `${kind}${number}`;
      if (!known.has(id)) return "";
      cited.add(id);
      return match;
    })
    .replace(/[ \t]+([.,;:!?。，；：])/g, "$1")
    .trim();
  return {
    answer: cleaned,
    sources: sources.map((source) => ({ ...source, cited: cited.has(source.id) })),
  };
}

export async function runAgent(options: {
  question: string;
  history?: Array<{ role: "user" | "assistant"; content: string }>;
  language?: string | null;
  callModel: CallModel;
  runQuery: RunQuery;
  docs: DocIndex;
  maxRounds?: number;
  maxToolCalls?: number;
}): Promise<AgentResult> {
  const maxRounds = options.maxRounds ?? 4;
  const maxToolCalls = options.maxToolCalls ?? 6;
  const messages: ChatMessage[] = [
    { role: "system", content: systemPrompt(options.language ?? null) },
    ...(options.history ?? []).map((turn) => ({ role: turn.role, content: turn.content })),
    { role: "user", content: options.question },
  ];
  const sources: Source[] = [];
  const docIds = new Map<string, string>();
  let queryCount = 0;
  let toolCalls = 0;

  async function executeQuery(args: QueryArguments): Promise<string> {
    let built: BuiltQuery;
    try {
      built = buildQuery({
        dataset: String(args.dataset ?? ""),
        filters: toFilters(args.filters),
        order_by: args.order_by ? String(args.order_by) : undefined,
        direction: args.direction === "asc" ? "asc" : "desc",
        limit: args.limit === undefined ? undefined : Number(args.limit),
        columns: Array.isArray(args.columns) ? args.columns.map(String) : undefined,
      });
    } catch (error) {
      if (error instanceof QueryError) return JSON.stringify({ error: error.message });
      throw error;
    }
    let rows: Array<Record<string, unknown>>;
    try {
      rows = await options.runQuery(built);
    } catch (error) {
      const message = error instanceof Error ? error.message : "query failed";
      return JSON.stringify({ error: `Dataset unavailable: ${message}` });
    }
    queryCount += 1;
    const id = `Q${queryCount}`;
    const compact = compactRows(rows);
    sources.push({
      id,
      type: "query",
      dataset: built.dataset,
      description: describeQuery(built),
      rowCount: rows.length,
      rows: compact.rows.slice(0, 15),
      cited: false,
    });
    return JSON.stringify({
      source: id,
      row_count: rows.length,
      rows: compact.rows,
      ...(compact.truncated ? { note: "Rows truncated for length." } : {}),
      ...(rows.length === 0 ? { note: "No rows matched. Try a broader filter." } : {}),
    });
  }

  function executeDocSearch(query: string): string {
    const hits = options.docs.search(query, 3);
    if (!hits.length) return "No matching passages.";
    return hits
      .map(({ chunk }) => {
        let id = docIds.get(chunk.id);
        if (!id) {
          id = `D${docIds.size + 1}`;
          docIds.set(chunk.id, id);
          sources.push({
            id,
            type: "doc",
            path: chunk.path,
            title: chunk.title,
            heading: chunk.heading,
            excerpt: excerpt(chunk.text, 600),
            cited: false,
          });
        }
        return `[${id}] ${chunk.title} › ${chunk.heading}\n${excerpt(chunk.text, 600)}`;
      })
      .join("\n\n");
  }

  let answer = "";
  let rounds = 0;
  for (; rounds < maxRounds; rounds += 1) {
    const reply = await options.callModel(messages, { tools: TOOLS, toolChoice: "auto" });
    const calls = reply.tool_calls ?? [];
    if (!calls.length) {
      answer = reply.content ?? "";
      break;
    }
    messages.push({ role: "assistant", content: reply.content ?? null, tool_calls: calls });
    for (const call of calls) {
      toolCalls += 1;
      const args = parseArguments(call.function?.arguments);
      let content: string;
      if (toolCalls > maxToolCalls) {
        content = JSON.stringify({ error: "Tool budget used up. Answer with what you have." });
      } else if (call.function?.name === "query_data") {
        content = await executeQuery(args as QueryArguments);
      } else if (call.function?.name === "search_docs") {
        content = executeDocSearch(String(args.query ?? ""));
      } else {
        content = JSON.stringify({ error: `Unknown tool ${call.function?.name}.` });
      }
      messages.push({ role: "tool", tool_call_id: call.id, content });
    }
  }

  if (!answer) {
    messages.push({
      role: "user",
      content: "Answer now from the tool results above, with source ids. Do not call tools.",
    });
    const reply = await options.callModel(messages, { tools: TOOLS, toolChoice: "none" });
    answer = reply.content ?? "";
    rounds += 1;
  }

  const finalized = finalizeAnswer(answer, sources);
  return { ...finalized, toolCalls, rounds };
}
