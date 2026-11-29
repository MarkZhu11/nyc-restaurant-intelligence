// Minimal client for any OpenAI-compatible chat completions endpoint (Groq by default; Gemini's
// OpenAI endpoint, OpenRouter, a self-hosted Ollama or vLLM server, OpenAI itself).

import type { CallModel, ChatMessage, ToolCall } from "./agent.ts";

export interface LlmConfig {
  baseUrl: string;
  model: string;
  apiKey: string;
  timeoutMs?: number;
  // Includes thinking tokens on reasoning models such as Gemini 3, so keep it generous.
  maxTokens?: number;
  // Sent as reasoning_effort when set ("low" keeps Gemini's thinking short and cheap).
  reasoningEffort?: string;
  // Used when the main model is rate-limited (429) or still overloaded (5xx) after one
  // retry. Once used, it stays in use for the rest of the question so a tool-calling turn is
  // not split across models.
  fallbackModel?: string;
  // Pause before retrying an overloaded model (tests pass 0).
  retryDelayMs?: number;
}

export class LlmError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "LlmError";
    this.status = status;
  }
}

export const DEFAULT_BASE_URL = "https://api.groq.com/openai/v1";
// Groq shut down llama-3.3-70b-versatile for free/developer tiers in August 2026 and names
// openai/gpt-oss-120b (open weights, tool use) as its replacement.
export const DEFAULT_MODEL = "openai/gpt-oss-120b";

// Gemini 3.x and gpt-oss always reason before answering, and the reasoning counts against
// max_tokens and the free-tier token quota; "low" keeps it short. Other models get no
// reasoning parameter unless configured.
export function defaultReasoningEffort(baseUrl: string, model = ""): string | undefined {
  return isGemini(baseUrl) || /gpt-oss/.test(model) ? "low" : undefined;
}

function isGemini(baseUrl: string): boolean {
  return /generativelanguage\.googleapis\.com/.test(baseUrl);
}

// Gemini's free tier sometimes answers 503 "high demand" for the newest model; an older,
// widely available Flash model is the default fallback.
export const DEFAULT_GEMINI_FALLBACK = "gemini-2.5-flash";

// Groq's smaller gpt-oss model has its own free-tier quota.
export const DEFAULT_GROQ_FALLBACK = "openai/gpt-oss-20b";

export function defaultFallbackModel(baseUrl: string, model: string): string | undefined {
  if (isGemini(baseUrl)) return model !== DEFAULT_GEMINI_FALLBACK ? DEFAULT_GEMINI_FALLBACK : undefined;
  if (/api\.groq\.com/.test(baseUrl) && model === "openai/gpt-oss-120b") return DEFAULT_GROQ_FALLBACK;
  return undefined;
}

const OVERLOADED = new Set([500, 502, 503]);
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function normalizeToolCalls(raw: unknown): ToolCall[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((call) => call && typeof call === "object" && call.function?.name)
    .map((call, index) => ({
      id: String(call.id || `call_${index}`),
      type: "function" as const,
      function: {
        name: String(call.function.name),
        arguments: typeof call.function.arguments === "string"
          ? call.function.arguments
          : JSON.stringify(call.function.arguments ?? {}),
      },
      ...(call.extra_content && typeof call.extra_content === "object"
        ? { extra_content: call.extra_content }
        : {}),
    }));
}

// Fallback for providers that reject tool_choice "none" on a conversation with tool calls:
// drop the tools and replay the calls and results as plain text.
export function flattenToolMessages(messages: ChatMessage[]): ChatMessage[] {
  return messages.map((message) => {
    if (message.role === "tool") {
      return { role: "user", content: `Tool result:\n${message.content ?? ""}` };
    }
    if (message.role === "assistant" && message.tool_calls?.length) {
      const calls = message.tool_calls
        .map((call) => `${call.function.name}(${call.function.arguments})`)
        .join("\n");
      return { role: "assistant", content: `${message.content ?? ""}\nCalled tools:\n${calls}`.trim() };
    }
    return message;
  });
}

// Short, key-free reason from an OpenAI- or Google-style error body, for the response.
export function providerMessage(body: unknown): string {
  const first = Array.isArray(body) ? body[0] : body;
  const error = (first as { error?: { message?: unknown } } | null)?.error;
  const message = typeof error?.message === "string" ? error.message : "no details";
  return message.replace(/(AIza|sk-|gsk_)[\w-]+/g, "[key]").replace(/\s+/g, " ").slice(0, 160);
}

const INVALID_KEY = /API_KEY_INVALID|API key not valid|invalid_api_key|PERMISSION_DENIED/i;

export function createModelCaller(config: LlmConfig, fetchImpl: typeof fetch = fetch): CallModel {
  const endpoint = `${config.baseUrl.replace(/\/$/, "")}/chat/completions`;

  let activeModel = config.model;

  async function once(messages: ChatMessage[], tools: unknown[] | null, toolChoice: string) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), config.timeoutMs ?? 25_000);
    try {
      const response = await fetchImpl(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(config.apiKey ? { Authorization: `Bearer ${config.apiKey}` } : {}),
        },
        body: JSON.stringify({
          model: activeModel,
          messages,
          ...(tools ? { tools, tool_choice: toolChoice } : {}),
          temperature: 0.1,
          max_tokens: config.maxTokens ?? 2048,
          ...(config.reasoningEffort ? { reasoning_effort: config.reasoningEffort } : {}),
        }),
        signal: controller.signal,
      });
      const body = await response.json().catch(() => ({}));
      return { status: response.status, body };
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        throw new LlmError(504, "The language model took too long to answer.");
      }
      throw new LlmError(502, "The language model service could not be reached.");
    } finally {
      clearTimeout(timeout);
    }
  }

  return async (messages, { tools, toolChoice }) => {
    let result = await once(messages, tools, toolChoice);
    if (OVERLOADED.has(result.status)) {
      await sleep(config.retryDelayMs ?? 1500);
      result = await once(messages, tools, toolChoice);
    }
    // Free-tier quotas are per model, so a second model often still has room.
    const busy = result.status === 429 || OVERLOADED.has(result.status);
    if (busy && config.fallbackModel && activeModel !== config.fallbackModel) {
      console.warn(`LLM ${activeModel} busy (${result.status}); using ${config.fallbackModel}`);
      activeModel = config.fallbackModel;
      result = await once(messages, tools, toolChoice);
    }
    // Open models sometimes emit a malformed tool call (Groq: "tool_use_failed"); one retry
    // usually succeeds.
    const errorText = () => JSON.stringify(result.body);
    if (result.status === 400 && errorText().includes("tool_use_failed")) {
      result = await once(messages, tools, toolChoice);
    }
    if (result.status === 400 && toolChoice === "none" && !INVALID_KEY.test(errorText())) {
      result = await once(flattenToolMessages(messages), null, toolChoice);
    }
    if (result.status === 429) {
      throw new LlmError(429, "The free model quota is busy. Try again in a minute.");
    }
    if (OVERLOADED.has(result.status)) {
      console.error("LLM overloaded", result.status, errorText().slice(0, 300));
      throw new LlmError(503, "The language model is overloaded right now. Try again in a minute.");
    }
    if (
      result.status === 401 || result.status === 403 ||
      (result.status === 400 && INVALID_KEY.test(errorText()))
    ) {
      throw new LlmError(503, "The assistant's model key is missing or invalid.");
    }
    if (result.status < 200 || result.status >= 300) {
      console.error("LLM request failed", result.status, errorText().slice(0, 400));
      if (result.status === 404) {
        throw new LlmError(502, `Model ${activeModel} is not available for this key; set LLM_MODEL.`);
      }
      throw new LlmError(
        502,
        `The language model returned an error (${result.status}: ${providerMessage(result.body)}).`,
      );
    }
    const message = result.body?.choices?.[0]?.message ?? {};
    return {
      role: "assistant",
      content: typeof message.content === "string" ? message.content : null,
      tool_calls: normalizeToolCalls(message.tool_calls),
    };
  };
}
