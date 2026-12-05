import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { alertsApi, api, type Agent, type AlertEvent, type AlertStatus, type Health, type Meta, type Page, type Run, type Sample, type Scenario, type Span } from "../api/client";
import { Badge, Button, Card, Empty, ErrorNote, Field, Loading, Metric, controlClass } from "../components/ui";
import { useI18n } from "../i18n/I18n";
import { ms, num, pct, when } from "../lib/format";

function useLoad<T>(path: string | null, refresh = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  useEffect(() => {
    if (!path) return;
    let stop = false;
    setLoading(true);
    api<T>(path)
      .then((value) => {
        if (!stop) {
          setData(value);
          setError(null);
        }
      })
      .catch((reason: Error) => {
        if (!stop) setError(reason.message);
      })
      .finally(() => {
        if (!stop) setLoading(false);
      });
    return () => {
      stop = true;
    };
  }, [path, refresh]);
  return { data, error, loading, setData };
}

export function OverviewPage() {
  const { t } = useI18n();
  const stats = useLoad<{
    agents: number;
    runs: number;
    last_functional_success: number | null;
    last_p95_ms: number | null;
    last_cost_usd: number | null;
    recent: Run[];
  }>("/api/v1/stats");
  if (stats.loading) return <Loading label={t.common.loading} />;
  if (stats.error || !stats.data) return <ErrorNote message={stats.error || t.common.error} />;
  return (
    <div className="space-y-6">
      <h1 className="font-display text-3xl font-semibold">{t.app.overview}</h1>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric label={t.app.agents} value={String(stats.data.agents)} />
        <Metric label={t.app.runs} value={String(stats.data.runs)} />
        <Metric label="Success" value={pct(stats.data.last_functional_success)} />
        <Metric label="P95" value={ms(stats.data.last_p95_ms)} />
      </div>
      <p className="text-sm text-muted">Costo: {stats.data.last_cost_usd === null ? t.common.na : num(stats.data.last_cost_usd, 4)}</p>
      {stats.data.recent.length === 0 ? (
        <Empty title={t.common.empty} action={<Link to="/app/demo"><Button>Demo Lab</Button></Link>} />
      ) : (
        <RunTable runs={stats.data.recent} />
      )}
    </div>
  );
}

export function AgentsPage() {
  const { t } = useI18n();
  const list = useLoad<Page<Agent>>("/api/v1/agents");
  if (list.loading) return <Loading label={t.common.loading} />;
  if (list.error || !list.data) return <ErrorNote message={list.error || t.common.error} />;
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="font-display text-3xl font-semibold">{t.app.agents}</h1>
        <Link to="/app/agents/new"><Button>Nuevo</Button></Link>
      </div>
      {list.data.items.length === 0 ? <Empty title={t.common.empty} /> : list.data.items.map((agent) => (
        <Link key={agent.id} to={`/app/agents/${agent.id}`} className="block">
          <Card>
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="font-semibold">{agent.name}</h2>
                <p className="text-sm text-muted">{agent.endpoint_url}</p>
              </div>
              <Badge status={agent.mode} />
            </div>
          </Card>
        </Link>
      ))}
    </div>
  );
}

export function AgentFormPage() {
  const { t } = useI18n();
  const navigate = useNavigate();
  const { id } = useParams();
  const existing = useLoad<Agent>(id ? `/api/v1/agents/${id}` : null);
  const [error, setError] = useState<string | null>(null);
  const [check, setCheck] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: "",
    description: "",
    endpoint_url: "http://127.0.0.1:8081/invoke",
    adapter_mode: "zentriks",
    headers: "{}",
    secret_ref: "",
    timeout_ms: 5000,
    request_template: "{}",
    response_paths: "{}",
    instrumentation: "contract",
    variant: "custom",
    mode: "deterministic",
    chaos_supported: false,
  });
  useEffect(() => {
    if (!existing.data) return;
    setForm({
      name: existing.data.name,
      description: existing.data.description,
      endpoint_url: existing.data.endpoint_url,
      adapter_mode: existing.data.adapter_mode,
      headers: JSON.stringify(existing.data.headers, null, 2),
      secret_ref: existing.data.secret_ref || "",
      timeout_ms: existing.data.timeout_ms,
      request_template: JSON.stringify(existing.data.request_template, null, 2),
      response_paths: JSON.stringify(existing.data.response_paths, null, 2),
      instrumentation: existing.data.instrumentation,
      variant: existing.data.variant,
      mode: existing.data.mode,
      chaos_supported: existing.data.chaos_supported,
    });
  }, [existing.data]);

  async function save() {
    setError(null);
    let headers: Record<string, string>;
    let request_template: Record<string, unknown>;
    let response_paths: Record<string, unknown>;
    try {
      headers = JSON.parse(form.headers);
      request_template = JSON.parse(form.request_template);
      response_paths = JSON.parse(form.response_paths);
    } catch {
      setError("JSON inválido");
      return;
    }
    const body = { ...form, headers, request_template, response_paths, secret_ref: form.secret_ref || null };
    try {
      const saved = await api<Agent>(id ? `/api/v1/agents/${id}` : "/api/v1/agents", {
        method: id ? "PATCH" : "POST",
        body: JSON.stringify(body),
      });
      navigate(`/app/agents/${saved.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    }
  }

  async function testConnection() {
    if (!id) return;
    setCheck(null);
    try {
      const result = await api<{ ok: boolean; error: string | null; task_status: string | null }>(`/api/v1/agents/${id}/check`, { method: "POST" });
      setCheck(result.ok ? `OK · ${result.task_status}` : result.error || "Error");
    } catch (reason) {
      setCheck(reason instanceof Error ? reason.message : t.common.error);
    }
  }

  if (id && existing.loading) return <Loading label={t.common.loading} />;
  return (
    <Card className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{id ? form.name || id : "Nuevo agente"}</h1>
      {error ? <ErrorNote message={error} /> : null}
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="Nombre"><input className={controlClass} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field>
        <Field label="URL"><input className={controlClass} value={form.endpoint_url} onChange={(event) => setForm({ ...form, endpoint_url: event.target.value })} /></Field>
        <Field label="Modo">
          <select className={controlClass} value={form.mode} onChange={(event) => setForm({ ...form, mode: event.target.value })}>
            <option value="deterministic">deterministic</option>
            <option value="llm">llm</option>
          </select>
        </Field>
        <Field label="Variante">
          <select className={controlClass} value={form.variant} onChange={(event) => setForm({ ...form, variant: event.target.value })}>
            <option value="fragile">fragile</option>
            <option value="resilient">resilient</option>
            <option value="custom">custom</option>
          </select>
        </Field>
        <Field label="Adaptador">
          <select className={controlClass} value={form.adapter_mode} onChange={(event) => setForm({ ...form, adapter_mode: event.target.value })}>
            <option value="zentriks">zentriks</option>
            <option value="generic">generic</option>
          </select>
        </Field>
        <Field label="Instrumentación">
          <select className={controlClass} value={form.instrumentation} onChange={(event) => setForm({ ...form, instrumentation: event.target.value })}>
            <option value="none">none</option>
            <option value="contract">contract</option>
            <option value="sdk">sdk</option>
          </select>
        </Field>
        <Field label="Timeout ms"><input className={controlClass} type="number" value={form.timeout_ms} onChange={(event) => setForm({ ...form, timeout_ms: Number(event.target.value) })} /></Field>
        <Field label="secret_ref"><input className={controlClass} value={form.secret_ref} onChange={(event) => setForm({ ...form, secret_ref: event.target.value })} placeholder="NOMBRE_DE_VARIABLE" /></Field>
      </div>
      <Field label="Descripción"><textarea className={controlClass} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
      <Field label="Headers"><textarea className={`${controlClass} font-mono`} rows={4} value={form.headers} onChange={(event) => setForm({ ...form, headers: event.target.value })} /></Field>
      <Field label="Request template"><textarea className={`${controlClass} font-mono`} rows={4} value={form.request_template} onChange={(event) => setForm({ ...form, request_template: event.target.value })} /></Field>
      <Field label="Response paths"><textarea className={`${controlClass} font-mono`} rows={3} value={form.response_paths} onChange={(event) => setForm({ ...form, response_paths: event.target.value })} /></Field>
      <label className="flex items-center gap-2 text-sm font-semibold">
        <input type="checkbox" checked={form.chaos_supported} onChange={(event) => setForm({ ...form, chaos_supported: event.target.checked })} />
        Chaos integrado
      </label>
      <div className="flex flex-wrap gap-2">
        <Button onClick={save}>{t.common.save}</Button>
        {id ? <Button variant="ghost" onClick={testConnection}>Test connection</Button> : null}
      </div>
      {check ? <p className="text-sm font-semibold">{check}</p> : null}
    </Card>
  );
}

export function ScenariosPage() {
  const { t } = useI18n();
  const [refresh, setRefresh] = useState(0);
  const list = useLoad<Page<Scenario>>("/api/v1/scenarios", refresh);
  const [draft, setDraft] = useState({ id: "", name: "", description: "", input: "{}", expected: "{}", weight: 1, tags: "read_only" });
  const [error, setError] = useState<string | null>(null);

  function edit(row: Scenario) {
    setDraft({
      id: row.id,
      name: row.name,
      description: row.description,
      input: JSON.stringify(row.input, null, 2),
      expected: JSON.stringify(row.expected, null, 2),
      weight: row.weight,
      tags: row.tags.join(", "),
    });
  }

  async function save() {
    setError(null);
    let input: Record<string, unknown>;
    let expected: Record<string, unknown>;
    try {
      input = JSON.parse(draft.input);
      expected = JSON.parse(draft.expected);
    } catch {
      setError("JSON inválido");
      return;
    }
    const body = { name: draft.name, description: draft.description, input, expected, weight: Number(draft.weight), tags: draft.tags.split(",").map((item) => item.trim()).filter(Boolean) };
    try {
      await api(draft.id ? `/api/v1/scenarios/${draft.id}` : "/api/v1/scenarios", { method: draft.id ? "PATCH" : "POST", body: JSON.stringify(body) });
      setDraft({ id: "", name: "", description: "", input: "{}", expected: "{}", weight: 1, tags: "read_only" });
      setRefresh((value) => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    }
  }

  async function duplicate(row: Scenario) {
    await api("/api/v1/scenarios", { method: "POST", body: JSON.stringify({ name: `${row.name} copy`, description: row.description, input: row.input, expected: row.expected, weight: row.weight, tags: row.tags }) });
    setRefresh((value) => value + 1);
  }

  async function remove(id: string) {
    await api(`/api/v1/scenarios/${id}`, { method: "DELETE" });
    setRefresh((value) => value + 1);
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
      <div className="space-y-3">
        <h1 className="font-display text-3xl font-semibold">{t.app.scenarios}</h1>
        {list.loading ? <Loading label={t.common.loading} /> : null}
        {list.data?.items.map((row) => (
          <Card key={row.id}>
            <div className="flex items-start justify-between gap-3">
              <button className="text-left" onClick={() => edit(row)}>
                <h2 className="font-semibold">{row.name}</h2>
                <p className="text-xs text-muted">{row.id} · v{row.version}</p>
              </button>
              <div className="flex gap-2">
                <Button variant="ghost" onClick={() => duplicate(row)}>Duplicar</Button>
                <Button variant="danger" onClick={() => remove(row.id)}>Eliminar</Button>
              </div>
            </div>
          </Card>
        ))}
      </div>
      <Card className="space-y-3">
        <h2 className="font-semibold">{draft.id ? `Editar ${draft.id}` : "Nuevo escenario"}</h2>
        {error ? <ErrorNote message={error} /> : null}
        <Field label="Nombre"><input className={controlClass} value={draft.name} onChange={(event) => setDraft({ ...draft, name: event.target.value })} /></Field>
        <Field label="Descripción"><input className={controlClass} value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} /></Field>
        <Field label="Peso"><input className={controlClass} type="number" value={draft.weight} onChange={(event) => setDraft({ ...draft, weight: Number(event.target.value) })} /></Field>
        <Field label="Tags"><input className={controlClass} value={draft.tags} onChange={(event) => setDraft({ ...draft, tags: event.target.value })} /></Field>
        <Field label="Input"><textarea className={`${controlClass} font-mono`} rows={5} value={draft.input} onChange={(event) => setDraft({ ...draft, input: event.target.value })} /></Field>
        <Field label="Expected"><textarea className={`${controlClass} font-mono`} rows={6} value={draft.expected} onChange={(event) => setDraft({ ...draft, expected: event.target.value })} /></Field>
        <Button onClick={save} disabled={!draft.name}>{t.common.save}</Button>
      </Card>
    </div>
  );
}

export function LaunchPage({ chaosFirst = false }: { chaosFirst?: boolean }) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const agents = useLoad<Page<Agent>>("/api/v1/agents");
  const scenarios = useLoad<Page<Scenario>>("/api/v1/scenarios");
  const meta = useLoad<Meta>("/api/v1/meta");
  const [agentId, setAgentId] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [mode, setMode] = useState("fixed_count");
  const [virtualUsers, setVirtualUsers] = useState(5);
  const [ramp, setRamp] = useState(1);
  const [duration, setDuration] = useState(60);
  const [maxTasks, setMaxTasks] = useState(30);
  const [timeout, setTimeoutSeconds] = useState(5);
  const [seed, setSeed] = useState(42);
  const [chaosType, setChaosType] = useState(chaosFirst ? "http_500" : "none");
  const [probability, setProbability] = useState(0.3);
  const [delay, setDelay] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const agent = agents.data?.items.find((item) => item.id === agentId);
  const chaosBlocked = chaosType !== "none" && agent && !agent.chaos_supported;
  const invalid = !agentId || picked.length === 0 || virtualUsers < 1 || maxTasks < 1 || Boolean(chaosBlocked) || (meta.data ? virtualUsers > meta.data.max_vus || maxTasks > meta.data.max_tasks : false);

  useEffect(() => {
    if (!agentId && agents.data?.items[0]) setAgentId(agents.data.items[0].id);
    if (picked.length === 0 && scenarios.data) setPicked(scenarios.data.items.map((item) => item.id));
  }, [agents.data, scenarios.data, agentId, picked.length]);

  async function start() {
    if (invalid) return;
    setError(null);
    try {
      const run = await api<Run>("/api/v1/runs", {
        method: "POST",
        body: JSON.stringify({
          name: chaosFirst ? "Chaos run" : "Stress run",
          agent_id: agentId,
          scenario_ids: picked,
          mode,
          virtual_users: virtualUsers,
          ramp_up_seconds: ramp,
          duration_seconds: duration,
          max_tasks: maxTasks,
          timeout_seconds: timeout,
          seed,
          chaos: { type: chaosType, probability, delay_ms: delay, first_attempt_only: true, seed },
        }),
      });
      navigate(`/app/runs/${run.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{chaosFirst ? t.app.chaos : t.app.stress}</h1>
      {chaosBlocked ? <ErrorNote message="Chaos no está integrado en este agente. Hace falta que sus dependencias reciban el run_id, como tools-demo." /> : null}
      {error ? <ErrorNote message={error} /> : null}
      <Card className="grid gap-4 md:grid-cols-2">
        <Field label="Agente">
          <select className={controlClass} value={agentId} onChange={(event) => setAgentId(event.target.value)}>
            {agents.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </Field>
        <Field label="Modo">
          <select className={controlClass} value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="fixed_count">fixed_count</option>
            <option value="steady">steady</option>
          </select>
        </Field>
        <Field label="Usuarios"><input className={controlClass} type="number" value={virtualUsers} onChange={(event) => setVirtualUsers(Number(event.target.value))} /></Field>
        <Field label="Ramp-up s"><input className={controlClass} type="number" value={ramp} onChange={(event) => setRamp(Number(event.target.value))} /></Field>
        <Field label="Duración s"><input className={controlClass} type="number" value={duration} onChange={(event) => setDuration(Number(event.target.value))} /></Field>
        <Field label="Máximo de tareas"><input className={controlClass} type="number" value={maxTasks} onChange={(event) => setMaxTasks(Number(event.target.value))} /></Field>
        <Field label="Timeout s"><input className={controlClass} type="number" value={timeout} onChange={(event) => setTimeoutSeconds(Number(event.target.value))} /></Field>
        <Field label="Semilla"><input className={controlClass} type="number" value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></Field>
        <Field label="Chaos">
          <select className={controlClass} value={chaosType} onChange={(event) => setChaosType(event.target.value)}>
            {["none", "http_500", "http_429", "latency", "timeout", "invalid_json"].map((item) => <option key={item}>{item}</option>)}
          </select>
        </Field>
        <Field label="Probabilidad"><input className={controlClass} type="number" step="0.05" min="0" max="1" value={probability} onChange={(event) => setProbability(Number(event.target.value))} /></Field>
        <Field label="Delay ms"><input className={controlClass} type="number" value={delay} onChange={(event) => setDelay(Number(event.target.value))} /></Field>
        <div className="md:col-span-2 space-y-2">
          {scenarios.data?.items.map((item) => (
            <label key={item.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={picked.includes(item.id)} onChange={(event) => setPicked(event.target.checked ? [...picked, item.id] : picked.filter((id) => id !== item.id))} />
              {item.name}
            </label>
          ))}
        </div>
        <Button onClick={start} disabled={invalid}>Iniciar</Button>
      </Card>
    </div>
  );
}

export function RunsPage() {
  const { t } = useI18n();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const list = useLoad<Page<Run>>(`/api/v1/runs?limit=50${status ? `&status=${status}` : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.runs}</h1>
      <div className="flex flex-wrap gap-2">
        <select className={controlClass + " max-w-[180px]"} value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">Todos</option>
          {["queued", "running", "cancelling", "completed", "cancelled", "failed"].map((item) => <option key={item}>{item}</option>)}
        </select>
        <input className={controlClass + " max-w-xs"} placeholder="Nombre" value={q} onChange={(event) => setQ(event.target.value)} />
      </div>
      {list.loading ? <Loading label={t.common.loading} /> : null}
      {list.error ? <ErrorNote message={list.error} /> : null}
      {list.data && list.data.items.length === 0 ? <Empty title={t.common.empty} action={<Link to="/app/stress"><Button>Z-Stress</Button></Link>} /> : null}
      {list.data ? <RunTable runs={list.data.items} /> : null}
    </div>
  );
}

function RunTable({ runs }: { runs: Run[] }) {
  return (
    <div className="overflow-auto rounded-card border border-line bg-white">
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase text-muted">
          <tr><th className="p-3">Nombre</th><th>Estado</th><th>Éxito</th><th>P95</th><th>Inicio</th></tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.id} className="border-t border-line">
              <td className="p-3"><Link className="font-semibold text-accent" to={`/app/runs/${run.id}`}>{run.name}</Link></td>
              <td><Badge status={run.status} /></td>
              <td>{pct(run.metrics?.functional_success)}</td>
              <td>{ms(run.metrics?.p95_ms)}</td>
              <td className="pr-3">{when(run.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function RunDetailPage() {
  const { id = "" } = useParams();
  const { t } = useI18n();
  const [tick, setTick] = useState(0);
  const [live, setLive] = useState("rest");
  const [alertStatus, setAlertStatus] = useState<string | null>(null);
  const run = useLoad<Run>(`/api/v1/runs/${id}`, tick);
  const samples = useLoad<Page<Sample>>(`/api/v1/runs/${id}/samples?limit=50`, tick);
  const active = run.data && ["queued", "running", "cancelling"].includes(run.data.status);

  useEffect(() => {
    // Si la alerta llegó antes de abrir esta pantalla, el chip igual aparece.
    alertsApi
      .events(id)
      .then((data) => {
        if (data.items[0]) setAlertStatus((current) => current ?? data.items[0].status);
      })
      .catch(() => undefined);
  }, [id, run.data?.status]);

  useEffect(() => {
    if (!active) return;
    const idTimer = window.setInterval(() => setTick((value) => value + 1), 1000);
    return () => window.clearInterval(idTimer);
  }, [active]);

  useEffect(() => {
    let closed = false;
    let socket: WebSocket | null = null;
    let delay = 500;
    let timer = 0;
    const connect = () => {
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      socket = new WebSocket(`${proto}//${location.host}/api/v1/ws/runs/${id}`);
      socket.onopen = () => {
        delay = 500;
        setLive("ws");
        setTick((value) => value + 1);
      };
      socket.onmessage = (message) => {
        try {
          const data = JSON.parse(String(message.data)) as { type?: string; payload?: { status?: string } };
          if (data.type === "alert") setAlertStatus(data.payload?.status ?? "mock");
        } catch {
          // mensaje no JSON: solo refresca
        }
        setTick((value) => value + 1);
      };
      socket.onclose = () => {
        if (closed) return;
        setLive("reconnecting");
        timer = window.setTimeout(connect, delay);
        delay = Math.min(delay * 2, 5000);
      };
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(timer);
      socket?.close();
    };
  }, [id]);

  async function cancel() {
    await api(`/api/v1/runs/${id}/cancel`, { method: "POST" });
    setTick((value) => value + 1);
  }
  async function repeat() {
    const created = await api<Run>(`/api/v1/runs/${id}/repeat`, { method: "POST" });
    location.assign(`/app/runs/${created.id}`);
  }
  async function download(format: "json" | "csv") {
    const payload = await api<string | object>(`/api/v1/runs/${id}/export?format=${format}`);
    const blob = new Blob([typeof payload === "string" ? payload : JSON.stringify(payload, null, 2)], { type: format === "csv" ? "text/csv" : "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `run-${id}.${format}`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  if (run.loading && !run.data) return <Loading label={t.common.loading} />;
  if (run.error || !run.data) return <ErrorNote message={run.error || t.common.error} />;
  const metrics = run.data.metrics;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl font-semibold">{run.data.name}</h1>
          <p className="text-sm text-muted">{t.common.measured} · {live}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge status={run.data.status} />
          {alertStatus ? (
            <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-bold ${alertStatus === "suppressed" || alertStatus === "error" ? "bg-amber-100 text-warn" : "bg-danger/15 text-rose-700"}`}>
              {alertStatus === "suppressed" ? t.alerts.suppressedChip : t.alerts.sent} · {alertLabel(t, alertStatus)}
            </span>
          ) : null}
          {active ? <Button variant="danger" onClick={cancel}>{t.common.cancel}</Button> : <Button variant="ghost" onClick={repeat}>Repetir</Button>}
          <Button variant="ghost" onClick={() => download("json")}>JSON</Button>
          <Button variant="ghost" onClick={() => download("csv")}>CSV</Button>
        </div>
      </div>
      {run.data.error ? <ErrorNote message={run.data.error} /> : null}
      {!metrics ? <Empty title={t.common.empty} /> : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Metric label="Éxito funcional" value={pct(metrics.functional_success)} />
            <Metric label="P95" value={ms(metrics.p95_ms)} />
            <Metric label="Throughput" value={num(metrics.throughput_per_s)} />
            <Metric label="Concurrencia pico" value={String(metrics.peak_concurrency)} />
            <Metric label="Iniciadas" value={String(metrics.tasks_started)} />
            <Metric label="Finalizadas" value={String(metrics.tasks_completed)} />
            <Metric label="Cobertura" value={pct(metrics.evaluation_coverage)} />
            <Metric label="Costo USD" value={metrics.cost_usd === null ? t.common.na : num(metrics.cost_usd, 4)} />
          </div>
          <Card className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={run.data.series}>
                <CartesianGrid stroke="#DFE8F3" />
                <XAxis dataKey="t" stroke="#516079" />
                <YAxis stroke="#516079" domain={[0, 1]} />
                <Tooltip />
                <Line type="monotone" dataKey="functional_success" stroke="#1B17FF" dot={false} connectNulls />
              </LineChart>
            </ResponsiveContainer>
          </Card>
          <Card>
            <h2 className="font-semibold">Errores</h2>
            {Object.keys(metrics.errors).length === 0 ? <p className="text-sm text-muted">{t.common.empty}</p> : (
              <ul className="mt-2 text-sm">{Object.entries(metrics.errors).map(([key, value]) => <li key={key}>{key}: {value}</li>)}</ul>
            )}
          </Card>
        </>
      )}
      <Card className="overflow-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase text-muted"><tr><th>#</th><th>Escenario</th><th>HTTP</th><th>Funcional</th><th>Latencia</th><th>Error</th></tr></thead>
          <tbody>
            {samples.data?.items.map((sample) => (
              <tr key={sample.id} className="border-t border-line">
                <td className="py-2"><Link className="text-accent" to={`/app/blackbox/${sample.trace_id}`}>{sample.task_index}</Link></td>
                <td>{sample.scenario_id}</td>
                <td>{sample.http_status ?? t.common.na}</td>
                <td>{sample.functional_pass === null ? t.common.na : sample.functional_pass ? "pass" : "fail"}</td>
                <td>{ms(sample.latency_ms)}</td>
                <td>{sample.error_type ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

export function BlackBoxPage() {
  const { t } = useI18n();
  const [q, setQ] = useState("");
  const list = useLoad<Page<Sample>>(`/api/v1/traces?limit=50${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.blackbox}</h1>
      <input className={controlClass + " max-w-md"} placeholder="trace, escenario o error" value={q} onChange={(event) => setQ(event.target.value)} />
      {list.loading ? <Loading label={t.common.loading} /> : null}
      {list.data && list.data.items.length === 0 ? <Empty title={t.common.empty} /> : null}
      <div className="space-y-2">
        {list.data?.items.map((sample) => (
          <Link key={sample.trace_id + sample.task_index} to={`/app/blackbox/${sample.trace_id}`} className="block">
            <Card>
              <div className="flex items-center justify-between gap-3 text-sm">
                <span className="font-mono text-xs">{sample.trace_id}</span>
                <span>{sample.scenario_id}</span>
                <Badge status={sample.functional_pass === false ? "fail" : sample.status} />
              </div>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}

export function TracePage() {
  const { id = "" } = useParams();
  const { t } = useI18n();
  const trace = useLoad<{ sample: Sample | null; spans: Span[]; diagnosis: { facts: string[]; inferences: string[]; actions: string[] } }>(`/api/v1/traces/${id}`);
  const [message, setMessage] = useState<string | null>(null);
  async function replay() {
    setMessage(null);
    try {
      const run = await api<Run>(`/api/v1/traces/${id}/replay`, { method: "POST" });
      location.assign(`/app/runs/${run.id}`);
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : t.common.error);
    }
  }
  if (trace.loading) return <Loading label={t.common.loading} />;
  if (trace.error || !trace.data) return <ErrorNote message={trace.error || t.common.error} />;
  const spans = trace.data.spans;
  const starts = spans.map((span) => Date.parse(span.start_time)).filter((value) => !Number.isNaN(value));
  const origin = starts.length ? Math.min(...starts) : 0;
  const width = Math.max(1, ...spans.map((span) => (Date.parse(span.start_time) || origin) - origin + (span.duration_ms || 1)));
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="font-display text-2xl font-semibold">Traza</h1>
        <Button variant="ghost" onClick={replay}>Replay sandbox</Button>
      </div>
      {message ? <ErrorNote message={message} /> : null}
      <p className="font-mono text-xs text-muted">{id}</p>
      <Card className="space-y-3">
        {spans.length === 0 ? <p className="text-sm text-muted">Sin spans internos. Esta ejecución solo tiene métricas black-box.</p> : spans.map((span) => (
          <div key={span.id}>
            <div className="mb-1 flex justify-between text-xs"><span>{span.name} · {span.type} · intento {span.attempt}</span><span>{ms(span.duration_ms)}</span></div>
            <div className="h-3 rounded-full bg-ice">
              <div className={`h-3 rounded-full ${span.status === "error" ? "bg-danger" : "bg-accent"}`} style={{ width: `${Math.max(4, ((span.duration_ms || 1) / width) * 100)}%`, marginLeft: `${(((Date.parse(span.start_time) || origin) - origin) / width) * 100}%` }} />
            </div>
            {span.error_type ? <p className="text-xs text-rose-700">{span.error_type}</p> : null}
          </div>
        ))}
      </Card>
      <div className="grid gap-3 md:grid-cols-3">
        <Card><h2 className="font-semibold">Hechos</h2><ul className="mt-2 list-disc pl-4 text-sm text-muted">{trace.data.diagnosis.facts.map((item) => <li key={item}>{item}</li>)}</ul></Card>
        <Card><h2 className="font-semibold">Hipótesis</h2><ul className="mt-2 list-disc pl-4 text-sm text-muted">{trace.data.diagnosis.inferences.map((item) => <li key={item}>{item}</li>)}</ul></Card>
        <Card><h2 className="font-semibold">Acciones</h2><ul className="mt-2 list-disc pl-4 text-sm text-muted">{trace.data.diagnosis.actions.map((item) => <li key={item}>{item}</li>)}</ul></Card>
      </div>
    </div>
  );
}

export function GatePage() {
  const { t } = useI18n();
  const [refresh, setRefresh] = useState(0);
  const policies = useLoad<Page<{ id: string; name: string; body: Record<string, unknown> }>>("/api/v1/policies", refresh);
  const runs = useLoad<Page<Run>>("/api/v1/runs?limit=20");
  const [policyId, setPolicyId] = useState("demo-policy");
  const [runId, setRunId] = useState("");
  const [body, setBody] = useState("");
  const [report, setReport] = useState<{ result: string; rules: { name: string; status: string; reason: string; observed: unknown; threshold: unknown }[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const selected = policies.data?.items.find((item) => item.id === policyId);
    if (selected) setBody(JSON.stringify(selected.body, null, 2));
  }, [policies.data, policyId]);

  async function evaluate() {
    setError(null);
    try {
      const policy = JSON.parse(body);
      const result = await api<typeof report>(`/api/v1/runs/${runId}/evaluate`, { method: "POST", body: JSON.stringify({ policy }) });
      setReport(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.gate}</h1>
      <p className="text-sm text-muted">No es una certificación oficial.</p>
      {error ? <ErrorNote message={error} /> : null}
      <Card className="grid gap-3 md:grid-cols-2">
        <Field label="Política">
          <select className={controlClass} value={policyId} onChange={(event) => setPolicyId(event.target.value)}>
            {policies.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </Field>
        <Field label="Ejecución">
          <select className={controlClass} value={runId} onChange={(event) => setRunId(event.target.value)}>
            <option value="">Elegir</option>
            {runs.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </Field>
        <textarea className={`${controlClass} font-mono md:col-span-2`} rows={10} value={body} onChange={(event) => setBody(event.target.value)} />
        <Button onClick={evaluate} disabled={!runId || !body}>Evaluar</Button>
        <Button variant="ghost" onClick={async () => { await api("/api/v1/policies", { method: "POST", body: JSON.stringify({ name: "Nueva política", body: JSON.parse(body) }) }); setRefresh((value) => value + 1); }}>Guardar copia</Button>
      </Card>
      {report ? (
        <Card>
          <Badge status={report.result} />
          <ul className="mt-3 space-y-2 text-sm">
            {report.rules.map((rule) => (
              <li key={rule.name} className="border-t border-line pt-2">
                <strong>{rule.name}</strong> · {rule.status} — {rule.reason}
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
      {report?.result === "FAIL" && runId ? <AlertBlock runId={runId} /> : null}
    </div>
  );
}

function alertLabel(t: ReturnType<typeof useI18n>["t"], status: string) {
  return (t.alerts.status as Record<string, string>)[status] ?? status;
}

function AlertBlock({ runId }: { runId: string }) {
  const { t } = useI18n();
  const [events, setEvents] = useState<AlertEvent[]>([]);
  const [mode, setMode] = useState<string>("mock");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function load() {
    try {
      const data = await alertsApi.events(runId);
      setEvents(data.items);
      setMode(data.effective_mode);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    }
  }
  useEffect(() => {
    void load();
    // La alerta se despacha en segundo plano al cerrar el run: un segundo vistazo la encuentra.
    const timer = window.setTimeout(() => void load(), 2000);
    return () => window.clearTimeout(timer);
  }, [runId]);
  async function callAgain() {
    if (mode !== "mock" && !window.confirm(t.alerts.confirmCost)) return;
    setBusy(true);
    setError(null);
    try {
      await alertsApi.realert(runId);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    } finally {
      setBusy(false);
    }
  }
  const last = events[0];
  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-semibold">{t.alerts.gateTitle}</h2>
        {mode === "mock" ? <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-bold text-warn">{t.alerts.simulated}</span> : null}
      </div>
      {error ? <ErrorNote message={error} /> : null}
      {last ? (
        <div className="space-y-1 text-sm">
          <p>
            <strong>{alertLabel(t, last.status)}</strong> · {last.trigger} · {when(last.created_at)}
            {last.to ? ` · ${last.to}` : ""}
          </p>
          {last.suppressed_reason ? <p className="text-muted">{last.suppressed_reason}</p> : null}
          {last.error ? <p className="text-danger">{last.error}</p> : null}
          <p className="text-muted">{t.alerts.spoken}: «{last.text}»</p>
        </div>
      ) : (
        <p className="text-sm text-muted">{t.alerts.noEvent}</p>
      )}
      <Button variant="ghost" onClick={callAgain} disabled={busy}>{t.alerts.callAgain}</Button>
    </Card>
  );
}

function AlertSettingsCard() {
  const { t } = useI18n();
  const [status, setStatus] = useState<AlertStatus | null>(null);
  const [result, setResult] = useState<AlertEvent | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function load() {
    try {
      setStatus(await alertsApi.status());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    }
  }
  useEffect(() => {
    void load();
  }, []);
  async function testCall() {
    if (status?.effective_mode !== "mock" && !window.confirm(t.alerts.confirmCost)) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await alertsApi.testCall());
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-semibold">{t.alerts.settingsTitle}</h2>
        {status?.effective_mode === "mock" ? <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-bold text-warn">{t.alerts.simulated}</span> : null}
      </div>
      {error ? <ErrorNote message={error} /> : null}
      {status ? (
        <>
          <p>{t.alerts.effective}: <strong>{status.effective_mode}</strong> · {t.alerts.requested}: {status.requested_mode}</p>
          {status.fallback ? <p className="text-warn">{t.alerts.fallback}</p> : null}
          <p>{t.alerts.missing}: {status.missing.length ? status.missing.join(", ") : t.alerts.none}</p>
          <p>{t.alerts.destination}: {status.to ?? t.common.na} · {t.alerts.callsHour}: {status.calls_last_hour}/{status.max_calls_per_hour}</p>
          {status.cooldowns.map((item) => (
            <p key={`${item.agent_id}-${item.trigger}`} className="text-muted">{t.alerts.cooldown}: {item.agent_id} · {item.trigger} · {item.remaining_seconds}s</p>
          ))}
        </>
      ) : null}
      <Button onClick={testCall} disabled={busy || !status}>{t.alerts.testCall}</Button>
      {result ? <p className="text-muted">{alertLabel(t, result.status)} · «{result.text}»</p> : null}
    </Card>
  );
}

export function ComparePage() {
  const { t } = useI18n();
  const runs = useLoad<Page<Run>>("/api/v1/runs?limit=30");
  const [params] = useSearchParams();
  const [baseline, setBaseline] = useState(params.get("baseline") || "");
  const [candidate, setCandidate] = useState(params.get("candidate") || "");
  const [report, setReport] = useState<{ warnings: string[]; deltas: Record<string, { baseline: number | null; candidate: number | null; absolute: number | null; relative: number | null }>; scenarios: { scenario_id: string; absolute: number | null; relative: number | null }[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function load() {
    setError(null);
    try {
      setReport(await api(`/api/v1/compare?baseline=${baseline}&candidate=${candidate}`));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    }
  }
  useEffect(() => {
    if (params.get("baseline") && params.get("candidate")) void load();
    // Solo al llegar con parámetros (por ejemplo desde la historia del Demo Lab).
  }, []);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.compare}</h1>
      {error ? <ErrorNote message={error} /> : null}
      <Card className="grid gap-3 md:grid-cols-2">
        <Field label="Base"><select className={controlClass} value={baseline} onChange={(event) => setBaseline(event.target.value)}>{runOptions(runs.data)}</select></Field>
        <Field label="Candidato"><select className={controlClass} value={candidate} onChange={(event) => setCandidate(event.target.value)}>{runOptions(runs.data)}</select></Field>
        <Button onClick={load} disabled={!baseline || !candidate}>Comparar</Button>
      </Card>
      {report ? (
        <Card className="space-y-3">
          {report.warnings.map((warning) => <p key={warning} className="text-sm text-warn">{warning}</p>)}
          <table className="w-full text-left text-sm">
            <thead><tr><th>Métrica</th><th>Base</th><th>Candidato</th><th>Δ</th><th>Δ%</th></tr></thead>
            <tbody>
              {Object.entries(report.deltas).map(([key, value]) => (
                <tr key={key} className="border-t border-line">
                  <td className="py-1">{key}</td>
                  <td>{value.baseline ?? t.common.na}</td>
                  <td>{value.candidate ?? t.common.na}</td>
                  <td>{value.absolute ?? t.common.na}</td>
                  <td>{value.relative === null || value.relative === undefined ? t.common.na : pct(value.relative)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Button variant="ghost" onClick={() => downloadJson("compare.json", report)}>Exportar JSON</Button>
        </Card>
      ) : null}
    </div>
  );
}

export function DemoPage() {
  const { t } = useI18n();
  const [refresh, setRefresh] = useState(0);
  const status = useLoad<{ steps: Record<string, Run | null>; active_run_id: string | null }>("/api/v1/demo/status", refresh);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const navigate = useNavigate();
  const [story, setStory] = useState<{ step: string; run: Run; gate: string | null }[] | null>(null);
  const [storyRunning, setStoryRunning] = useState(false);
  useEffect(() => {
    if (!status.data?.active_run_id) return;
    const timer = window.setInterval(() => setRefresh((value) => value + 1), 1500);
    return () => window.clearInterval(timer);
  }, [status.data?.active_run_id]);

  async function run(step: string) {
    setError(null);
    try {
      await api(`/api/v1/demo/steps/${step}`, { method: "POST" });
      setRefresh((value) => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    }
  }
  async function waitRun(id: string): Promise<Run> {
    for (let attempt = 0; attempt < 360; attempt += 1) {
      const current = await api<Run>(`/api/v1/runs/${id}`);
      if (["completed", "failed", "cancelled", "interrupted"].includes(current.status)) return current;
      await new Promise((resolve) => window.setTimeout(resolve, 500));
    }
    throw new Error(`La ejecución ${id} no terminó a tiempo`);
  }
  async function runStory() {
    setError(null);
    setStoryRunning(true);
    setStory([]);
    const done: { step: string; run: Run; gate: string | null }[] = [];
    try {
      for (const step of ["baseline", "chaos", "recovery"]) {
        const created = await api<Run>(`/api/v1/demo/steps/${step}`, { method: "POST" });
        const finished = await waitRun(created.id);
        let gate: string | null = null;
        try {
          gate = (await api<{ result: string }>(`/api/v1/runs/${finished.id}/gate`)).result;
        } catch {
          gate = null;
        }
        done.push({ step, run: finished, gate });
        setStory([...done]);
        setRefresh((value) => value + 1);
      }
      const chaosRun = done.find((item) => item.step === "chaos");
      const recoveryRun = done.find((item) => item.step === "recovery");
      if (chaosRun && recoveryRun) navigate(`/app/compare?baseline=${chaosRun.run.id}&candidate=${recoveryRun.run.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t.common.error);
    } finally {
      setStoryRunning(false);
    }
  }
  async function reset() {
    await api("/api/v1/demo/reset", { method: "POST", body: JSON.stringify({ confirm: true }) });
    setConfirm(false);
    setRefresh((value) => value + 1);
  }
  async function download() {
    downloadJson("demo-session.json", await api("/api/v1/demo/export"));
  }
  const steps = ["baseline", "chaos", "recovery"] as const;
  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.demo}</h1>
      <p className="text-sm text-muted">Determinista. Cada paso usa el motor real. Sin clave de modelo.</p>
      {error ? <ErrorNote message={error} /> : null}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={runStory} disabled={storyRunning || Boolean(status.data?.active_run_id)}>{storyRunning ? t.app.storyRunning : t.app.story}</Button>
          <p className="text-sm text-muted">{t.app.storyHint}</p>
        </div>
        {story && story.length ? (
          <ol className="grid gap-2 md:grid-cols-3">
            {story.map((item) => (
              <li key={item.step} className="rounded-lg border border-line p-3 text-sm">
                <strong className="capitalize">{item.step}</strong>
                <p className="mt-1">Éxito {pct(item.run.metrics?.functional_success)} · p95 {ms(item.run.metrics?.p95_ms)}</p>
                <p className="mt-1">Gate {item.gate ? <Badge status={item.gate} /> : t.common.na}</p>
              </li>
            ))}
          </ol>
        ) : null}
      </Card>
      <div className="grid gap-3 md:grid-cols-3">
        {steps.map((step) => {
          const current = status.data?.steps[step];
          return (
            <Card key={step}>
              <h2 className="font-semibold capitalize">{step}</h2>
              {current ? <p className="mt-2 text-sm">Éxito {pct(current.metrics?.functional_success)} · <Badge status={current.status} /></p> : <p className="mt-2 text-sm text-muted">{t.common.empty}</p>}
              <div className="mt-3 flex gap-2">
                <Button onClick={() => run(step)} disabled={Boolean(status.data?.active_run_id)}>Ejecutar</Button>
                {current ? <Link to={`/app/runs/${current.id}`} className="text-sm font-semibold text-accent">Ver</Link> : null}
              </div>
            </Card>
          );
        })}
      </div>
      <div className="flex flex-wrap gap-2">
        <Link to={status.data?.steps.chaos && status.data.steps.recovery ? `/app/compare?baseline=${status.data.steps.chaos.id}&candidate=${status.data.steps.recovery.id}` : "/app/compare"}>
          <Button variant="ghost">{t.app.compareStory}</Button>
        </Link>
        <Button variant="ghost" onClick={download}>Descargar sesión</Button>
        <Button variant="danger" onClick={() => setConfirm(true)}>Reset demo</Button>
      </div>
      {confirm ? (
        <Card>
          <p className="text-sm">Esto borra las ejecuciones del Demo Lab. No afecta agentes ni runs creados fuera del laboratorio.</p>
          <div className="mt-3 flex gap-2">
            <Button variant="danger" onClick={reset}>Confirmar</Button>
            <Button variant="ghost" onClick={() => setConfirm(false)}>{t.common.cancel}</Button>
          </div>
        </Card>
      ) : null}
    </div>
  );
}

export function SettingsPage() {
  const { t } = useI18n();
  const meta = useLoad<Meta>("/api/v1/meta");
  const health = useLoad<Health>("/api/v1/health");
  if (meta.loading || health.loading) return <Loading label={t.common.loading} />;
  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.settings}</h1>
      <Card className="space-y-2 text-sm">
        <p>Versión {meta.data?.version}</p>
        <p>Máximo de usuarios {meta.data?.max_vus}</p>
        <p>Máximo de tareas {meta.data?.max_tasks}</p>
        <p>Duración máxima {meta.data?.max_duration_seconds}s</p>
        <p>RPS {meta.data?.max_rps}</p>
        <p>LLM {meta.data?.llm_configured ? meta.data.llm_provider : "LLM no configurado"}</p>
        <p>API {health.data?.status} · agent {health.data?.agent_demo} · tools {health.data?.tools_demo}</p>
        <p className="text-muted">La allowlist de destinos se edita en el servidor, no desde esta pantalla.</p>
      </Card>
      <AlertSettingsCard />
    </div>
  );
}

function runOptions(page: Page<Run> | null) {
  return (
    <>
      <option value="">Elegir</option>
      {page?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
    </>
  );
}

function downloadJson(name: string, value: unknown) {
  const blob = new Blob([JSON.stringify(value, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  URL.revokeObjectURL(url);
}
