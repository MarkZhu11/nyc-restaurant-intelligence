// Minimal client for any OpenAI-compatible chat completions endpoint (Groq, Gemini's OpenAI
// endpoint, OpenRouter, a self-hosted Ollama or vLLM server, OpenAI itself).

import type { CallModel, ChatMessage, ToolCall } from "./agent.ts";

export interface LlmConfig {
  baseUrl: string;
  model: string;
  apiKey: string;
  timeoutMs?: number;
  maxTokens?: number;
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
export const DEFAULT_MODEL = "llama-3.3-70b-versatile";

function normalizeToolCalls(raw: unknown): ToolCall[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((call) => call && typeof call === "object" && call.function?.name)
    .map((call, index) => ({
      id: String(call.id ?? `call_${index}`),
      type: "function" as const,
      function: {
        name: String(call.function.name),
        arguments: typeof call.function.arguments === "string"
          ? call.function.arguments
          : JSON.stringify(call.function.arguments ?? {}),
      },
    }));
}

export function createModelCaller(config: LlmConfig, fetchImpl: typeof fetch = fetch): CallModel {
  const endpoint = `${config.baseUrl.replace(/\/$/, "")}/chat/completions`;

  async function once(messages: ChatMessage[], tools: unknown[], toolChoice: string) {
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
          tools,
          tool_choice: toolChoice,
          temperature: 0.1,
          max_tokens: config.maxTokens ?? 700,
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
    if (result.status === 400 && JSON.stringify(result.body).includes("tool_use_failed")) {
      result = await once(messages, tools, toolChoice);
    }
    if (result.status === 429) {
      throw new LlmError(429, "The free model quota is busy. Try again in a minute.");
    }
    if (result.status === 401 || result.status === 403) {
      throw new LlmError(503, "The assistant's model key is missing or invalid.");
    }
    if (result.status < 200 || result.status >= 300) {
      console.error("LLM request failed", result.status, JSON.stringify(result.body).slice(0, 400));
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
