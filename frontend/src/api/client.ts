export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

// Con API_AUTH=all el backend exige una API key: la consola la guarda en este navegador (nunca en el build).
export const API_KEY_STORAGE = "zentriks-api-key";
export const AUTH_REQUIRED_EVENT = "zentriks-auth-required";

export function storedApiKey(): string | null {
  try {
    return window.localStorage.getItem(API_KEY_STORAGE);
  } catch {
    return null;
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const key = storedApiKey();
  if (key && !headers.has("X-API-Key") && !headers.has("Authorization")) headers.set("X-API-Key", key);
  const response = await fetch(path, { ...init, headers });
  if (response.status === 401) window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT));
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      detail = await response.text();
    }
    throw new ApiError(response.status, detail || response.statusText);
  }
  const type = response.headers.get("content-type") || "";
  if (type.includes("text/csv")) return (await response.text()) as T;
  return response.json() as Promise<T>;
}

// POST que responde NDJSON (una línea JSON por evento). Llama a onEvent apenas llega cada línea.
export async function apiStream<E>(path: string, body: unknown, onEvent: (event: E) => void, signal?: AbortSignal): Promise<void> {
  const headers = new Headers({ "Content-Type": "application/json" });
  const key = storedApiKey();
  if (key) headers.set("X-API-Key", key);
  const response = await fetch(path, { method: "POST", body: JSON.stringify(body), headers, signal });
  if (response.status === 401) window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT));
  if (!response.ok || !response.body) {
    let detail = response.statusText;
    try {
      const parsed = await response.json();
      detail = typeof parsed.detail === "string" ? parsed.detail : JSON.stringify(parsed.detail ?? parsed);
    } catch {
      /* sin cuerpo JSON */
    }
    throw new ApiError(response.status, detail || response.statusText);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (value) buffer += decoder.decode(value, { stream: true });
    let newline = buffer.indexOf("\n");
    while (newline >= 0) {
      const line = buffer.slice(0, newline).trim();
      buffer = buffer.slice(newline + 1);
      if (line) onEvent(JSON.parse(line) as E);
      newline = buffer.indexOf("\n");
    }
    if (done) break;
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer) as E);
}

export type Page<T> = { items: T[]; total: number; limit: number; offset: number };

export type Agent = {
  id: string;
  name: string;
  description: string;
  endpoint_url: string;
  method: string;
  adapter_mode: string;
  headers: Record<string, string>;
  secret_ref: string | null;
  timeout_ms: number;
  request_template: Record<string, unknown>;
  response_paths: Record<string, unknown>;
  instrumentation: string;
  variant: string;
  mode: string;
  chaos_supported: boolean;
  project: string;
};

export type Scenario = {
  id: string;
  name: string;
  description: string;
  input: Record<string, unknown>;
  expected: Record<string, unknown>;
  weight: number;
  tags: string[];
  version: number;
};

export type Metrics = {
  tasks_started: number;
  tasks_completed: number;
  tasks_cancelled: number;
  evaluated_tasks: number;
  functional_success: number | null;
  evaluation_coverage: number | null;
  transport_success: number | null;
  p50_ms: number | null;
  p95_ms: number | null;
  p99_ms: number | null;
  latency_population: number;
  throughput_per_s: number;
  elapsed_seconds: number;
  peak_concurrency: number;
  inflight?: number;
  errors: Record<string, number>;
  by_scenario: Record<string, { finished: number; passed: number; functional_success: number | null }>;
  cost_usd: number | null;
  max_retries_observed: number | null;
  samples_truncated?: boolean;
  budget_note?: string | null;
};

export type Run = {
  id: string;
  name: string;
  agent_id: string;
  status: string;
  mode: string;
  demo: boolean;
  demo_step: string | null;
  config: {
    virtual_users?: number;
    seed?: number;
    chaos?: { type?: string; probability?: number };
    agent?: { name?: string; variant?: string; mode?: string };
    scenarios?: { id: string }[];
    flow?: { id?: string; name?: string | null; target?: string | null };
  };
  metrics: Metrics | null;
  series: { t: number; functional_success: number | null; throughput_per_s: number; tasks_completed: number; inflight: number }[];
  error: string | null;
  samples_truncated: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type Sample = {
  id: string;
  task_index: number;
  scenario_id: string;
  trace_id: string;
  status: string;
  functional_pass: boolean | null;
  transport_ok: boolean;
  http_status: number | null;
  latency_ms: number | null;
  error_type: string | null;
  response: Record<string, unknown> | null;
};

export type Span = {
  id: string;
  parent_span_id: string | null;
  type: string;
  name: string;
  status: string;
  error_type: string | null;
  attempt: number;
  start_time: string;
  end_time: string | null;
  duration_ms: number | null;
  attributes: Record<string, unknown>;
};

export type Health = {
  status: string;
  version: string;
  database: string;
  agent_demo: string;
  tools_demo: string;
  llm_configured: boolean;
};

export type Meta = {
  version: string;
  max_vus: number;
  max_tasks: number;
  max_duration_seconds: number;
  max_rps: number;
  llm_configured: boolean;
  llm_provider: string | null;
  local_only: boolean;
};

export type AlertEvent = {
  id: string;
  run_id: string | null;
  agent_id: string | null;
  created_at: string | null;
  trigger: string;
  mode: string;
  status: "mock" | "queued" | "ringing" | "completed" | "error" | "suppressed" | string;
  suppressed_reason: string | null;
  provider_ref: string | null;
  text: string;
  error: string | null;
  to: string | null;
};

export type AlertStatus = {
  requested_mode: string;
  effective_mode: string;
  ready: boolean;
  missing: string[];
  fallback: boolean;
  to: string | null;
  cooldown_seconds: number;
  cooldowns: { agent_id: string | null; trigger: string; remaining_seconds: number }[];
  calls_last_hour: number;
  max_calls_per_hour: number;
  events: AlertEvent[];
};

export const alertsApi = {
  status: () => api<AlertStatus>("/api/v1/alerts/status"),
  events: (runId?: string) => api<{ items: AlertEvent[]; effective_mode: string }>(`/api/v1/alerts/events${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`),
  testCall: () => api<AlertEvent>("/api/v1/alerts/test-call", { method: "POST" }),
  realert: (runId: string) => api<AlertEvent>(`/api/v1/runs/${encodeURIComponent(runId)}/alert`, { method: "POST" }),
};
