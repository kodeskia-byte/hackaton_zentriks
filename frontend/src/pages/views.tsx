import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { alertsApi, api, apiStream, type Agent, type AlertEvent, type AlertStatus, type Health, type Meta, type Page, type Run, type Sample, type Scenario, type Span } from "../api/client";
import { Badge, Button, Card, Empty, ErrorNote, Field, Loading, Metric, PageIntro, controlClass } from "../components/ui";
import { useI18n } from "../i18n/I18n";
import { ArchitectureDiagram } from "./ArchitectureDiagram";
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

const overviewMap = [
  { to: "/app/demo", key: "demo" },
  { to: "/app/runs", key: "runs" },
  { to: "/app/blackbox", key: "blackbox" },
  { to: "/app/gate", key: "gate" },
  { to: "/app/compare", key: "compare" },
  { to: "/app/agents", key: "agents" },
  { to: "/app/scenarios", key: "scenarios" },
  { to: "/app/stress", key: "stress" },
  { to: "/app/chaos", key: "chaos" },
  { to: "/app/settings", key: "settings" },
] as const;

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
  const m = t.guides.metrics;
  return (
    <div className="space-y-6">
      <h1 className="font-display text-3xl font-semibold">{t.app.overview}</h1>
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.overview.body} points={t.guides.overview.points} />
      <ArchitectureDiagram />
      <Card>
        <h2 className="font-display text-xl font-semibold">{t.guides.mapTitle}</h2>
        <p className="mt-1 text-sm text-muted">{t.guides.mapBody}</p>
        <ul className="mt-4 grid gap-2 sm:grid-cols-2">
          {overviewMap.map((item) => (
            <li key={item.to}>
              <Link to={item.to} className="block rounded-xl border border-line px-3 py-2.5 hover:border-accent/40 hover:bg-ice">
                <span className="font-semibold text-accent">{t.app[item.key]}</span>
                <span className="mt-0.5 block text-sm text-muted">{t.guides.map[item.key]}</span>
              </Link>
            </li>
          ))}
        </ul>
      </Card>
      {stats.loading ? <Loading label={t.common.loading} /> : null}
      {!stats.loading && (stats.error || !stats.data) ? <ErrorNote message={stats.error || t.common.error} /> : null}
      {stats.data ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5">
            <Metric label={m.agents} value={String(stats.data.agents)} hint={m.agentsHint} />
            <Metric label={m.runs} value={String(stats.data.runs)} hint={m.runsHint} />
            <Metric label={m.success} value={pct(stats.data.last_functional_success)} hint={m.successHint} />
            <Metric label={m.p95} value={ms(stats.data.last_p95_ms)} hint={m.p95Hint} />
            <Metric label={m.cost} value={stats.data.last_cost_usd === null ? t.common.na : num(stats.data.last_cost_usd, 4)} hint={m.costHint} />
          </div>
          {stats.data.recent.length === 0 ? (
            <Empty title={t.common.empty} action={<Link to="/app/demo"><Button>Demo Lab</Button></Link>} />
          ) : (
            <RunTable runs={stats.data.recent} caption={t.guides.runsColumns} />
          )}
        </>
      ) : null}
    </div>
  );
}

export function AgentsPage() {
  const { t } = useI18n();
  const list = useLoad<Page<Agent>>("/api/v1/agents");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-display text-3xl font-semibold">{t.app.agents}</h1>
        <Link to="/app/agents/new"><Button>Nuevo</Button></Link>
      </div>
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.agents.body} points={t.guides.agents.points} />
      {list.loading ? <Loading label={t.common.loading} /> : null}
      {!list.loading && (list.error || !list.data) ? <ErrorNote message={list.error || t.common.error} /> : null}
      {list.data && list.data.items.length === 0 ? <Empty title={t.common.empty} /> : null}
      {list.data?.items.map((agent) => (
        <Link key={agent.id} to={`/app/agents/${agent.id}`} className="block">
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <h2 className="font-semibold">{agent.name}</h2>
                <p className="truncate text-sm text-muted">{agent.endpoint_url}</p>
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

  return (
    <div className="space-y-4">
    {id && existing.loading ? <Loading label={t.common.loading} /> : (
    <Card className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{id ? form.name || id : "Nuevo agente"}</h1>
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.agentForm.body} points={t.guides.agentForm.points} />
      {error ? <ErrorNote message={error} /> : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Nombre"><input className={controlClass} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field>
        <Field label="URL" hint={t.guides.fields.url}><input className={controlClass} value={form.endpoint_url} onChange={(event) => setForm({ ...form, endpoint_url: event.target.value })} /></Field>
        <Field label="Modo" hint={t.guides.fields.mode}>
          <select className={controlClass} value={form.mode} onChange={(event) => setForm({ ...form, mode: event.target.value })}>
            <option value="deterministic">Determinista, sin modelo</option>
            <option value="llm">Con modelo</option>
          </select>
        </Field>
        <Field label="Variante" hint={t.guides.fields.variant}>
          <select className={controlClass} value={form.variant} onChange={(event) => setForm({ ...form, variant: event.target.value })}>
            <option value="fragile">Frágil, no reintenta</option>
            <option value="resilient">Resiliente, reintenta</option>
            <option value="custom">Personalizada</option>
          </select>
        </Field>
        <Field label="Adaptador" hint={t.guides.fields.adapter}>
          <select className={controlClass} value={form.adapter_mode} onChange={(event) => setForm({ ...form, adapter_mode: event.target.value })}>
            <option value="zentriks">Zentral Agent</option>
            <option value="generic">generic</option>
          </select>
        </Field>
        <Field label="Instrumentación" hint={t.guides.fields.instrumentation}>
          <select className={controlClass} value={form.instrumentation} onChange={(event) => setForm({ ...form, instrumentation: event.target.value })}>
            <option value="none">none</option>
            <option value="contract">contract</option>
            <option value="sdk">sdk</option>
          </select>
        </Field>
        <Field label="Timeout ms"><input className={controlClass} type="number" value={form.timeout_ms} onChange={(event) => setForm({ ...form, timeout_ms: Number(event.target.value) })} /></Field>
        <Field label="Referencia del secreto" hint={t.guides.fields.secretRef}><input className={controlClass} value={form.secret_ref} onChange={(event) => setForm({ ...form, secret_ref: event.target.value })} placeholder="NOMBRE_DE_VARIABLE" /></Field>
      </div>
      <Field label="Descripción"><textarea className={controlClass} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
      <Field label="Headers"><textarea className={`${controlClass} font-mono`} rows={4} value={form.headers} onChange={(event) => setForm({ ...form, headers: event.target.value })} /></Field>
      <Field label="Plantilla del pedido" hint={t.guides.fields.requestTemplate}><textarea className={`${controlClass} font-mono`} rows={4} value={form.request_template} onChange={(event) => setForm({ ...form, request_template: event.target.value })} /></Field>
      <Field label="Campos de la respuesta" hint={t.guides.fields.responsePaths}><textarea className={`${controlClass} font-mono`} rows={3} value={form.response_paths} onChange={(event) => setForm({ ...form, response_paths: event.target.value })} /></Field>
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
    )}
    </div>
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
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.scenarios}</h1>
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.scenarios.body} points={t.guides.scenarios.points} />
      <div className="grid gap-4 md:grid-cols-[1fr_1fr]">
      <div className="space-y-3">
        {list.loading ? <Loading label={t.common.loading} /> : null}
        {list.data?.items.map((row) => (
          <Card key={row.id}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <button className="min-w-0 text-left" onClick={() => edit(row)}>
                <h2 className="font-semibold">{row.name}</h2>
                <p className="text-xs text-muted">{row.id} · v{row.version}</p>
              </button>
              <div className="flex shrink-0 gap-2">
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
        <Field label="Peso" hint={t.guides.fields.weight}><input className={controlClass} type="number" value={draft.weight} onChange={(event) => setDraft({ ...draft, weight: Number(event.target.value) })} /></Field>
        <Field label="Etiquetas" hint={t.guides.fields.tags}><input className={controlClass} value={draft.tags} onChange={(event) => setDraft({ ...draft, tags: event.target.value })} /></Field>
        <Field label="Entrada" hint={t.guides.fields.input}><textarea className={`${controlClass} font-mono`} rows={5} value={draft.input} onChange={(event) => setDraft({ ...draft, input: event.target.value })} /></Field>
        <Field label="Resultado esperado" hint={t.guides.fields.expected}><textarea className={`${controlClass} font-mono`} rows={6} value={draft.expected} onChange={(event) => setDraft({ ...draft, expected: event.target.value })} /></Field>
        <Button onClick={save} disabled={!draft.name}>{t.common.save}</Button>
      </Card>
      </div>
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
      <AgentHeading agent={chaosFirst ? "chaos" : "stress"} title={chaosFirst ? t.app.chaos : t.app.stress} />
      <PageIntro label={t.guides.label} how={t.guides.how} body={chaosFirst ? t.guides.chaos.body : t.guides.stress.body} points={chaosFirst ? t.guides.chaos.points : t.guides.stress.points} />
      {chaosBlocked ? <ErrorNote message="Chaos no está integrado en este agente. Hace falta que sus dependencias reciban el run_id, como tools-demo." /> : null}
      {error ? <ErrorNote message={error} /> : null}
      <Card className="grid gap-4 sm:grid-cols-2">
        <Field label="Agente" hint={t.guides.fields.agent}>
          <select className={controlClass} value={agentId} onChange={(event) => setAgentId(event.target.value)}>
            {agents.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </Field>
        <Field label="Modo" hint={t.guides.fields.runMode}>
          <select className={controlClass} value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="fixed_count">Cantidad fija</option>
            <option value="steady">Continua</option>
          </select>
        </Field>
        <Field label="Usuarios a la vez" hint={t.guides.fields.users}><input className={controlClass} type="number" value={virtualUsers} onChange={(event) => setVirtualUsers(Number(event.target.value))} /></Field>
        <Field label="Segundos de arranque" hint={t.guides.fields.ramp}><input className={controlClass} type="number" value={ramp} onChange={(event) => setRamp(Number(event.target.value))} /></Field>
        <Field label="Duración (segundos)" hint={t.guides.fields.duration}><input className={controlClass} type="number" value={duration} onChange={(event) => setDuration(Number(event.target.value))} /></Field>
        <Field label="Máximo de tareas" hint={t.guides.fields.maxTasks}><input className={controlClass} type="number" value={maxTasks} onChange={(event) => setMaxTasks(Number(event.target.value))} /></Field>
        <Field label="Tiempo de espera (segundos)" hint={t.guides.fields.timeout}><input className={controlClass} type="number" value={timeout} onChange={(event) => setTimeoutSeconds(Number(event.target.value))} /></Field>
        <Field label="Semilla" hint={t.guides.fields.seed}><input className={controlClass} type="number" value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></Field>
        <Field label="Fallo a inyectar" hint={t.guides.fields.chaos}>
          <select className={controlClass} value={chaosType} onChange={(event) => setChaosType(event.target.value)}>
            {[
              ["none", "Ninguno"],
              ["http_500", "Error del servidor"],
              ["http_429", "Demasiadas peticiones"],
              ["latency", "Lentitud"],
              ["timeout", "Tiempo agotado"],
              ["invalid_json", "Respuesta ilegible"],
            ].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
        <Field label="Probabilidad del fallo" hint={t.guides.fields.probability}><input className={controlClass} type="number" step="0.05" min="0" max="1" value={probability} onChange={(event) => setProbability(Number(event.target.value))} /></Field>
        <Field label="Demora extra (ms)" hint={t.guides.fields.delay}><input className={controlClass} type="number" value={delay} onChange={(event) => setDelay(Number(event.target.value))} /></Field>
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
  const [agentId, setAgentId] = useState("");
  const [mode, setMode] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [refresh, setRefresh] = useState(0);
  const agents = useLoad<Page<Agent>>("/api/v1/agents");
  const query = new URLSearchParams({ limit: "50" });
  if (status) query.set("status", status);
  if (q) query.set("q", q);
  if (agentId) query.set("agent_id", agentId);
  if (mode) query.set("mode", mode);
  if (since) query.set("since", since);
  if (until) query.set("until", until);
  const list = useLoad<Page<Run>>(`/api/v1/runs?${query.toString()}`, refresh);

  useEffect(() => {
    const handler = () => setRefresh((v) => v + 1);
    window.addEventListener("zentriks-flow-finished", handler);
    return () => window.removeEventListener("zentriks-flow-finished", handler);
  }, []);

  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.runs}</h1>
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.runs.body} points={t.guides.runs.points} />
      <p className="text-sm text-muted">{t.guides.runsFilters}</p>
      <div className="flex flex-wrap gap-2">
        <select aria-label={t.app.filterStatus} className={controlClass + " w-full sm:w-auto sm:max-w-[180px]"} value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">{t.app.allStatuses}</option>
          {[["queued", "En cola"], ["running", "En curso"], ["cancelling", "Cancelando"], ["completed", "Terminada"], ["cancelled", "Cancelada"], ["failed", "Fallida"]].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <select aria-label={t.app.agentSelect} className={controlClass + " w-full sm:w-auto sm:max-w-[180px]"} value={agentId} onChange={(event) => setAgentId(event.target.value)}>
          <option value="">{t.app.allAgents}</option>
          {agents.data?.items.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
        </select>
        <select aria-label={t.app.filterMode} className={controlClass + " w-full sm:w-auto sm:max-w-[180px]"} value={mode} onChange={(event) => setMode(event.target.value)}>
          <option value="">{t.app.allModes}</option>
          <option value="fixed_count">Cantidad fija</option>
          <option value="steady">Continua</option>
        </select>
        <input aria-label={t.app.filterName} className={controlClass + " w-full sm:w-auto sm:max-w-xs"} placeholder={t.app.filterName} value={q} onChange={(event) => setQ(event.target.value)} />
        <input aria-label={t.app.filterFrom} className={controlClass + " w-full sm:w-auto sm:max-w-[160px]"} type="date" value={since} onChange={(event) => setSince(event.target.value)} />
        <input aria-label={t.app.filterTo} className={controlClass + " w-full sm:w-auto sm:max-w-[160px]"} type="date" value={until} onChange={(event) => setUntil(event.target.value)} />
      </div>
      {list.loading ? <Loading label={t.common.loading} /> : null}
      {list.error ? <ErrorNote message={list.error} /> : null}
      {list.data && list.data.items.length === 0 ? <Empty title={t.common.empty} action={<Link to="/app/stress"><Button>Z-Stress</Button></Link>} /> : null}
      {list.data ? <RunTable runs={list.data.items} caption={t.guides.runsColumns} /> : null}
    </div>
  );
}

function RunTable({ runs, caption }: { runs: Run[]; caption?: string }) {
  return (
    <div className="space-y-2">
      {caption ? <p className="text-sm text-muted">{caption}</p> : null}
      <div className="overflow-auto rounded-card border border-line bg-white">
      <table className="w-full min-w-[520px] text-left text-sm">
          <thead className="text-xs uppercase text-muted">
            <tr>
              <th className="p-3">Nombre</th>
              <th>Estado</th>
              <th title="Parte de las tareas cuyo resultado fue el correcto">Éxito</th>
              <th title="Tiempo bajo el cual terminó el 95 % de las tareas">P95</th>
              <th>Inicio</th>
            </tr>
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
          {active ? <Button variant="danger" onClick={cancel}>{t.common.cancel}</Button> : run.data.mode === "flow" ? (
            run.data.config.flow?.id ? (
              <Link
                to={`/app/terminal?${new URLSearchParams({ flow: run.data.config.flow.id, base: run.data.config.flow.target || "", autorun: "1" }).toString()}`}
                className="inline-flex items-center rounded-full border border-line px-3 py-1.5 text-sm font-semibold text-accent hover:bg-ice"
              >
                Re-ejecutar
              </Link>
            ) : null
          ) : <Button variant="ghost" onClick={repeat}>Repetir</Button>}
          <Button variant="ghost" onClick={() => download("json")}>JSON</Button>
          <Button variant="ghost" onClick={() => download("csv")}>CSV</Button>
        </div>
      </div>
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.runDetail.body} points={t.guides.runDetail.points} />
      {run.data.error ? <ErrorNote message={run.data.error} /> : null}
      {run.data.mode === "flow" ? <FlowSteps run={run.data} samples={samples.data?.items ?? []} /> : null}
      {!metrics ? <Empty title={t.common.empty} /> : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
            <Metric label={t.guides.metrics.success} value={pct(metrics.functional_success)} hint={t.guides.metrics.successHint} />
            <Metric label={t.guides.metrics.p95} value={ms(metrics.p95_ms)} hint={t.guides.metrics.p95Hint} />
            <Metric label={t.guides.metrics.throughput} value={num(metrics.throughput_per_s)} hint={t.guides.metrics.throughputHint} />
            <Metric label={t.guides.metrics.concurrency} value={String(metrics.peak_concurrency)} hint={t.guides.metrics.concurrencyHint} />
            <Metric label={t.guides.metrics.started} value={String(metrics.tasks_started)} hint={t.guides.metrics.startedHint} />
            <Metric label={t.guides.metrics.finished} value={String(metrics.tasks_completed)} hint={t.guides.metrics.finishedHint} />
            <Metric label={t.guides.metrics.coverage} value={pct(metrics.evaluation_coverage)} hint={t.guides.metrics.coverageHint} />
            <Metric label={t.guides.metrics.cost} value={metrics.cost_usd === null ? t.common.na : num(metrics.cost_usd, 4)} hint={t.guides.metrics.costHint} />
          </div>
          <Card>
            <p className="mb-2 text-sm text-muted">{t.guides.runChart}</p>
            <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={run.data.series}>
                <CartesianGrid stroke="#DFE8F3" />
                <XAxis dataKey="t" stroke="#516079" />
                <YAxis stroke="#516079" domain={[0, 1]} />
                <Tooltip />
                <Line type="monotone" dataKey="functional_success" stroke="#1B17FF" dot={false} connectNulls />
              </LineChart>
            </ResponsiveContainer>
            </div>
          </Card>
          <Card>
            <h2 className="font-semibold">Errores</h2>
            <p className="mt-1 text-sm text-muted">{t.guides.errorsNote}</p>
            {Object.keys(metrics.errors).length === 0 ? null : (
              <ul className="mt-2 text-sm">{Object.entries(metrics.errors).map(([key, value]) => <li key={key}>{key}: {value}</li>)}</ul>
            )}
          </Card>
        </>
      )}
      <Card className="overflow-auto">
        <p className="mb-3 text-sm text-muted">{t.guides.runSamples}</p>
        <table className="w-full min-w-[560px] text-left text-sm">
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
      <AgentHeading agent="blackbox" title={t.app.blackbox} />
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.blackbox.body} points={t.guides.blackbox.points} />
      <input aria-label={t.guides.searchTraces} className={controlClass + " w-full sm:max-w-md"} placeholder={t.guides.searchTraces} value={q} onChange={(event) => setQ(event.target.value)} />
      {list.loading ? <Loading label={t.common.loading} /> : null}
      {list.data && list.data.items.length === 0 ? <Empty title={t.common.empty} /> : null}
      <div className="space-y-2">
        {list.data?.items.map((sample) => (
          <Link key={sample.trace_id + sample.task_index} to={`/app/blackbox/${sample.trace_id}`} className="block">
            <Card>
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="font-mono text-xs break-all">{sample.trace_id}</span>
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
      <div className="flex flex-wrap items-center justify-between gap-2">
        <AgentHeading agent="blackbox" title="Traza" small />
        <Button variant="ghost" onClick={replay}>Replay sandbox</Button>
      </div>
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.trace.body} points={t.guides.trace.points} />
      {message ? <ErrorNote message={message} /> : null}
      <p className="font-mono text-xs text-muted">{id}</p>
      <Card className="space-y-3">
        {spans.length === 0 ? <p className="text-sm text-muted">Sin spans internos. Esta ejecución solo tiene métricas black-box.</p> : spans.map((span) => (
          <div key={span.id}>
            <div className="mb-1 flex flex-wrap justify-between gap-1 text-xs"><span>{span.name} · {span.type} · intento {span.attempt}</span><span>{ms(span.duration_ms)}</span></div>
            <div className="h-3 rounded-full bg-ice">
              <div className={`h-3 rounded-full ${span.status === "error" ? "bg-danger" : "bg-accent"}`} style={{ width: `${Math.max(4, ((span.duration_ms || 1) / width) * 100)}%`, marginLeft: `${(((Date.parse(span.start_time) || origin) - origin) / width) * 100}%` }} />
            </div>
            {span.error_type ? <p className="text-xs text-rose-700">{span.error_type}</p> : null}
          </div>
        ))}
      </Card>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Card><h2 className="font-semibold">Hechos</h2><p className="mt-1 text-xs text-muted">{t.guides.traceFacts}</p><ul className="mt-2 list-disc pl-4 text-sm text-muted">{trace.data.diagnosis.facts.map((item) => <li key={item}>{item}</li>)}</ul></Card>
        <Card><h2 className="font-semibold">Hipótesis</h2><p className="mt-1 text-xs text-muted">{t.guides.traceGuess}</p><ul className="mt-2 list-disc pl-4 text-sm text-muted">{trace.data.diagnosis.inferences.map((item) => <li key={item}>{item}</li>)}</ul></Card>
        <Card><h2 className="font-semibold">Qué revisar</h2><p className="mt-1 text-xs text-muted">{t.guides.traceNext}</p><ul className="mt-2 list-disc pl-4 text-sm text-muted">{trace.data.diagnosis.actions.map((item) => <li key={item}>{item}</li>)}</ul></Card>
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
      <AgentHeading agent="gate" title={t.app.gate} />
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.gate.body} points={t.guides.gate.points} />
      {error ? <ErrorNote message={error} /> : null}
      <Card className="grid gap-3 sm:grid-cols-2">
        <Field label="Política" hint={t.guides.fields.policy}>
          <select className={controlClass} value={policyId} onChange={(event) => setPolicyId(event.target.value)}>
            {policies.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </Field>
        <Field label="Ejecución" hint={t.guides.fields.run}>
          <select className={controlClass} value={runId} onChange={(event) => setRunId(event.target.value)}>
            <option value="">Elegir</option>
            {runs.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </Field>
        <p className="text-sm text-muted md:col-span-2">{t.guides.gateEditor}</p>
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

function FlowSteps({ run, samples }: { run: Run; samples: Sample[] }) {
  const { t } = useI18n();
  const artifacts = useLoad<{ items: { name: string; url: string; bytes: number }[] }>(`/api/v1/runs/${run.id}/artifacts`);
  const files = new Map((artifacts.data?.items ?? []).map((item) => [item.name, item.url]));
  const flow = (run.config as { flow?: { target?: string; read_only?: boolean } }).flow;
  const steps = [...samples].sort((a, b) => a.task_index - b.task_index);
  const trace = files.get("trace.zip");
  return (
    <Card className="space-y-3">
      <div>
        <h2 className="font-semibold">{t.flows.title}</h2>
        <p className="text-sm text-muted">{t.flows.intro}</p>
        {flow?.target ? (
          <p className="mt-1 text-xs text-muted">
            {t.flows.target}: {flow.target}
            {flow.read_only ? ` · ${t.flows.readOnly}` : ""}
          </p>
        ) : null}
      </div>
      <ol className="space-y-2">
        {steps.map((sample) => {
          const info = (sample.response ?? {}) as { step?: string; action?: string; error?: string | null; screenshot?: string | null };
          const shot = info.screenshot ? files.get(info.screenshot) : undefined;
          return (
            <li key={sample.id} className="flex flex-wrap items-start gap-3 border-t border-line pt-2 text-sm">
              <Badge status={sample.functional_pass ? "pass" : "fail"} />
              <div className="min-w-0 flex-1">
                <p className="break-words">
                  <strong>{sample.task_index + 1}.</strong> {info.step ?? sample.scenario_id}
                </p>
                <p className="text-xs text-muted">{ms(sample.latency_ms)}</p>
                {info.error ? <p className="text-xs text-danger">{info.error}</p> : null}
              </div>
              {shot ? (
                <a href={shot} target="_blank" rel="noreferrer">
                  <img src={shot} alt={info.screenshot ?? ""} className="h-20 w-32 rounded border border-line object-cover object-top" loading="lazy" />
                </a>
              ) : null}
            </li>
          );
        })}
      </ol>
      {trace ? (
        <p className="text-sm">
          <a className="font-semibold text-accent" href={trace}>{t.flows.trace}</a> <span className="text-muted">· {t.flows.traceHint}</span>
        </p>
      ) : artifacts.data && !artifacts.data.items.length ? <p className="text-sm text-muted">{t.flows.noArtifacts}</p> : null}
    </Card>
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
      <AgentHeading agent="compare" title={t.app.compare} />
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.compare.body} points={t.guides.compare.points} />
      {error ? <ErrorNote message={error} /> : null}
      <Card className="grid gap-3 sm:grid-cols-2">
        <Field label="Base" hint={t.guides.fields.baseline}><select className={controlClass} value={baseline} onChange={(event) => setBaseline(event.target.value)}>{runOptions(runs.data)}</select></Field>
        <Field label="Candidato" hint={t.guides.fields.candidate}><select className={controlClass} value={candidate} onChange={(event) => setCandidate(event.target.value)}>{runOptions(runs.data)}</select></Field>
        <Button onClick={load} disabled={!baseline || !candidate}>Comparar</Button>
      </Card>
      {report ? (
        <Card className="space-y-3">
          {report.warnings.map((warning) => <p key={warning} className="text-sm text-warn">{warning}</p>)}
          <p className="text-sm text-muted">{t.guides.compareTable}</p>
          <div className="overflow-auto">
          <table className="w-full min-w-[480px] text-left text-sm">
            <thead><tr><th>Qué se compara</th><th>Base</th><th>Candidato</th><th>Δ</th><th>Δ%</th></tr></thead>
            <tbody>
              {Object.entries(report.deltas).map(([key, value]) => (
                <tr key={key} className="border-t border-line">
                  <td className="py-1">{t.guides.metricNames[key as keyof typeof t.guides.metricNames] ?? key}</td>
                  <td>{value.baseline ?? t.common.na}</td>
                  <td>{value.candidate ?? t.common.na}</td>
                  <td>{value.absolute ?? t.common.na}</td>
                  <td>{value.relative === null || value.relative === undefined ? t.common.na : pct(value.relative)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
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
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.demo.body} points={t.guides.demo.points} />
      {error ? <ErrorNote message={error} /> : null}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={runStory} disabled={storyRunning || Boolean(status.data?.active_run_id)}>{storyRunning ? t.app.storyRunning : t.app.story}</Button>
          <p className="text-sm text-muted">{t.app.storyHint}</p>
        </div>
        {story && story.length ? (
          <ol className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {story.map((item) => (
              <li key={item.step} className="rounded-lg border border-line p-3 text-sm">
                <strong>{t.guides.demoSteps[item.step as "baseline" | "chaos" | "recovery"].title}</strong>
                <p className="mt-1">Éxito de la tarea {pct(item.run.metrics?.functional_success)} · P95 {ms(item.run.metrics?.p95_ms)}</p>
                <p className="mt-1">Reglas {item.gate ? <Badge status={item.gate} /> : t.common.na}</p>
              </li>
            ))}
          </ol>
        ) : null}
      </Card>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {steps.map((step) => {
          const current = status.data?.steps[step];
          return (
            <Card key={step}>
              <h2 className="font-semibold">{t.guides.demoSteps[step].title}</h2>
              <p className="mt-1 text-sm text-muted">{t.guides.demoSteps[step].body}</p>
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
        <Button variant="ghost" onClick={download}>Descargar resultados</Button>
        <Button variant="danger" onClick={() => setConfirm(true)}>Borrar pruebas de la demo</Button>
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

type TerminalHistory = {
  items: { flow_id: string; status: string; returncode: number; run_id: string | null; base_url: string | null; duration_ms: number; at: string }[];
  counts: Record<string, number>;
  total: number;
};

type FlowDefinition = { id: string; file: string; name: string | null; target: string | null; read_only: boolean | null; own_test_target: boolean; steps: number };

type FlowStreamEvent =
  | { type: "line"; text: string }
  | { type: "result"; flow_id: string; returncode: number; output: string; status: string; run_id: string | null; artifacts: { name: string; bytes: number }[] };

const DEFAULT_FLOW_BASE = "https://zentriks-demo-site.vercel.app";

export function TerminalPage() {
  const { t } = useI18n();
  const [params, setParams] = useSearchParams();
  const [definitions, setDefinitions] = useState<FlowDefinition[]>([]);
  const [history, setHistory] = useState<TerminalHistory | null>(null);
  const [flowId, setFlowId] = useState(params.get("flow") || "zentriks_demo_site");
  const [baseUrl, setBaseUrl] = useState(params.get("base") ?? DEFAULT_FLOW_BASE);
  const [headed, setHeaded] = useState(false);
  const [running, setRunning] = useState(false);
  const [output, setOutput] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [artifacts, setArtifacts] = useState<{ name: string; bytes: number }[]>([]);
  const outputRef = useRef<HTMLPreElement>(null);
  const autorun = useRef(params.get("autorun") === "1");

  async function loadHistory() {
    try {
      setHistory(await api<TerminalHistory>("/api/v1/flows/history"));
    } catch {
      setHistory(null);
    }
  }

  useEffect(() => {
    void loadHistory();
    api<{ items: FlowDefinition[] }>("/api/v1/flows/definitions")
      .then((data) => setDefinitions(data.items))
      .catch(() => setDefinitions([]));
  }, []);

  async function run(target = flowId, base = baseUrl) {
    setRunning(true);
    setOutput("");
    setStatus(null);
    setRunId(null);
    setArtifacts([]);
    try {
      await apiStream<FlowStreamEvent>("/api/v1/flows/run/stream", { flow_id: target, base_url: base || null, headed, no_upload: false }, (event) => {
        if (event.type === "line") {
          setOutput((current) => (current ? current + "\n" : "") + event.text);
          return;
        }
        setStatus(event.status);
        setRunId(event.run_id);
        setArtifacts(event.artifacts || []);
      });
      // Dispara refresh en la página de ejecuciones
      window.dispatchEvent(new CustomEvent("zentriks-flow-finished"));
    } catch (reason) {
      setOutput((current) => (current ? current + "\n" : "") + (reason instanceof Error ? reason.message : "Error"));
      setStatus("failed");
    } finally {
      setRunning(false);
      void loadHistory();
    }
  }

  // Re-ejecución desde el detalle de un run: /app/terminal?flow=<id>&base=<url>&autorun=1
  useEffect(() => {
    if (!autorun.current) return;
    autorun.current = false;
    setParams({}, { replace: true });
    void run(flowId, baseUrl);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    outputRef.current?.scrollTo(0, outputRef.current.scrollHeight);
  }, [output]);

  const selected = definitions.find((item) => item.id === flowId);
  const known = definitions.some((item) => item.id === flowId);

  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">Terminal</h1>
      <PageIntro label={t.guides.label} how={t.guides.how} body="Ejecutá flujos Playwright desde la plataforma. El comando corre en el servidor y la salida aparece paso a paso." points={["Elegí un flujo", "Configurá la URL base", "Opcionalmente abrí el navegador visible", "Presioná Ejecutar"]} />
      <Card className="space-y-3">
        <Field label="Flujo" hint={selected ? `${selected.name || selected.id} · ${selected.steps} pasos${selected.read_only ? " · solo lectura" : ""}` : "Flujos de flows/definitions/"}>
          <select className={controlClass} value={known ? flowId : ""} onChange={(e) => setFlowId(e.target.value)} disabled={running}>
            {!known ? <option value="">{definitions.length ? "Elegir" : "Cargando..."}</option> : null}
            {definitions.map((item) => (
              <option key={item.id} value={item.id}>{item.id} ({item.steps} pasos)</option>
            ))}
          </select>
        </Field>
        <Field label="URL base" hint="Destino del flujo (reemplaza ${EXT_BASE_URL})">
          <input className={controlClass} value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://..." disabled={running} />
        </Field>
        <label className="flex items-center gap-2 text-sm font-semibold">
          <input type="checkbox" checked={headed} onChange={(e) => setHeaded(e.target.checked)} disabled={running} />
          Abrir navegador visible (--headed)
        </label>
        <Button onClick={() => void run()} disabled={running || !known}>{running ? "Ejecutando..." : "Ejecutar"}</Button>
      </Card>
      {artifacts.length ? (
        <Card className="space-y-2">
          <h2 className="font-semibold text-sm">Artefactos ({artifacts.length})</h2>
          <ul className="space-y-1 text-xs">
            {artifacts.map((a) => (
              <li key={a.name} className="flex items-center justify-between gap-2 rounded-lg bg-ice px-2 py-1">
                <span className="font-mono break-all">{a.name}</span>
                <span className="shrink-0 text-muted">{Math.round(a.bytes / 1024)} KB</span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
      {output || running ? (
        <Card className="p-0 overflow-hidden">
          <div className="flex items-center justify-between border-b border-line bg-ice px-3 py-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted">Salida{running ? " · en vivo" : ""}</span>
            <div className="flex items-center gap-2">
              {status ? <Badge status={status} /> : running ? <Badge status="running" /> : null}
              {runId ? <Link to={`/app/runs/${runId}`} className="text-xs font-semibold text-accent hover:underline">Ver run →</Link> : null}
            </div>
          </div>
          <pre ref={outputRef} className="max-h-96 overflow-auto bg-navy p-4 text-xs leading-relaxed text-ice whitespace-pre-wrap">{output || "Iniciando navegador..."}</pre>
        </Card>
      ) : null}
      <Card className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-semibold text-sm">Historial de ejecuciones ({history?.total ?? 0})</h2>
          <Button variant="ghost" onClick={() => void loadHistory()}>Actualizar</Button>
        </div>
        {history && history.total ? (
          <>
            <div className="flex flex-wrap gap-2 text-xs">
              {Object.entries(history.counts).map(([id, count]) => (
                <span key={id} className="rounded-full bg-ice px-2 py-1 font-mono">{id}: {count}</span>
              ))}
            </div>
            <ul className="space-y-1 text-xs">
              {history.items.slice(0, 20).map((item) => (
                <li key={`${item.at}-${item.flow_id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-ice px-2 py-1">
                  <span className="font-mono break-all">{item.flow_id}</span>
                  <span className="flex items-center gap-2">
                    <Badge status={item.status} />
                    <span className="text-muted">{(item.duration_ms / 1000).toFixed(1)} s</span>
                    <span className="text-muted">{new Date(item.at).toLocaleString()}</span>
                    {item.run_id ? <Link to={`/app/runs/${item.run_id}`} className="font-semibold text-accent hover:underline">run →</Link> : null}
                    <button type="button" className="font-semibold text-accent hover:underline disabled:opacity-50" disabled={running} onClick={() => { setFlowId(item.flow_id); if (item.base_url) setBaseUrl(item.base_url); void run(item.flow_id, item.base_url || ""); }}>
                      Re-ejecutar
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="text-sm text-muted">Todavía no hay ejecuciones desde la terminal.</p>
        )}
      </Card>
    </div>
  );
}


export function SettingsPage() {
  const { t } = useI18n();
  const meta = useLoad<Meta>("/api/v1/meta");
  const health = useLoad<Health>("/api/v1/health");
  if (meta.loading || health.loading) {
    return (
      <div className="space-y-4">
        <h1 className="font-display text-3xl font-semibold">{t.app.settings}</h1>
        <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.settings.body} points={t.guides.settings.points} />
        <Loading label={t.common.loading} />
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <h1 className="font-display text-3xl font-semibold">{t.app.settings}</h1>
      <PageIntro label={t.guides.label} how={t.guides.how} body={t.guides.settings.body} points={t.guides.settings.points} />
      <Card className="space-y-2 text-sm">
        <p>Versión de este laboratorio: {meta.data?.version}</p>
        <p>Tope de usuarios en paralelo: {meta.data?.max_vus}. Una prueba no puede pasar de este número.</p>
        <p>Tope de tareas por prueba: {meta.data?.max_tasks}.</p>
        <p>Tope de duración: {meta.data?.max_duration_seconds} segundos.</p>
        <p>Tope de peticiones por segundo: {meta.data?.max_rps}.</p>
        <p>Modelo de lenguaje: {meta.data?.llm_configured ? meta.data.llm_provider : "no configurado. La demo determinista no lo necesita."}</p>
        <p>Estado local: servicio {health.data?.status}, agente de ejemplo {health.data?.agent_demo}, herramientas {health.data?.tools_demo}.</p>
        <p className="text-muted">Los destinos permitidos se editan en el servidor, no desde esta pantalla.</p>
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

/** Encabezado de una vista de agente Z con la foto de su robot (las mismas de la sala de agentes). */
const AGENT_ROBOTS: Record<string, { name: string; color: string }> = {
  stress: { name: "Z-Stress", color: "#3B82F6" },
  chaos: { name: "Z-Chaos", color: "#EF4444" },
  blackbox: { name: "Z-BlackBox", color: "#0EA5E9" },
  gate: { name: "Z-Gate", color: "#22C55E" },
  compare: { name: "Z-Compare", color: "#8B5CF6" },
};

function AgentHeading({ agent, title, small = false }: { agent: keyof typeof AGENT_ROBOTS; title: string; small?: boolean }) {
  const robot = AGENT_ROBOTS[agent];
  return (
    <div className="flex items-center gap-3">
      <img
        src={`/agents/z-${agent}.jpg`}
        alt={robot.name}
        title={robot.name}
        className={`${small ? "h-11 w-11" : "h-14 w-14"} shrink-0 rounded-xl object-cover shadow-card ring-2`}
        style={{ ["--tw-ring-color" as string]: robot.color }}
      />
      <h1 className={`font-display font-semibold ${small ? "text-2xl" : "text-3xl"}`}>{title}</h1>
    </div>
  );
}
