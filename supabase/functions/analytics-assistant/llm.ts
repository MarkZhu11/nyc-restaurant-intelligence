// Minimal client for any OpenAI-compatible chat completions endpoint (Gemini's OpenAI
// endpoint by default; Groq, OpenRouter, a self-hosted Ollama or vLLM server, OpenAI itself).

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
}

export class LlmError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "LlmError";
    this.status = status;
  }
}

export const DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/";
export const DEFAULT_MODEL = "gemini-3.8-flash";

// Gemini thinks before answering and cannot switch it off on 3.x models; "low" keeps the
// thinking budget small. Other providers get no reasoning parameter unless configured.
export function defaultReasoningEffort(baseUrl: string): string | undefined {
  return /generativelanguage\.googleapis\.com/.test(baseUrl) ? "low" : undefined;
}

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

const INVALID_KEY = /API_KEY_INVALID|API key not valid|invalid_api_key|PERMISSION_DENIED/i;

export function createModelCaller(config: LlmConfig, fetchImpl: typeof fetch = fetch): CallModel {
  const endpoint = `${config.baseUrl.replace(/\/$/, "")}/chat/completions`;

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
          model: config.model,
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
    if (
      result.status === 401 || result.status === 403 ||
      (result.status === 400 && INVALID_KEY.test(errorText()))
    ) {
      throw new LlmError(503, "The assistant's model key is missing or invalid.");
    }
    if (result.status < 200 || result.status >= 300) {
      console.error("LLM request failed", result.status, errorText().slice(0, 400));
      throw new LlmError(502, "The language model returned an error.");
    }
    const message = result.body?.choices?.[0]?.message ?? {};
    return {
      role: "assistant",
      content: typeof message.content === "string" ? message.content : null,
      tool_calls: normalizeToolCalls(message.tool_calls),
    };
  };
}
