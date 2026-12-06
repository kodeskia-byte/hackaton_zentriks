import { ArrowDown, ArrowUp, MonitorUp } from "lucide-react";
import { Bar, BarChart, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export type Visual = {
  kind: "bars" | "ranking" | "verdict" | "pair";
  title: string;
  unit?: string;
  target?: number;
  items: { label: string; value?: number | null; success?: number | null; count?: number; unit?: string; base?: number | null; candidate?: number | null; higher_is_better?: boolean }[];
  rules?: { label: string; value: number }[];
  base?: string;
  candidate?: string;
};

export type ScreenAgent = { id: string; name: string; color: string; photo: string; headline: string; findings: string[]; visual?: Visual };
export type ScreenOverview = { overview: string; runs_total: number; mean_success: number | null; gate: Record<string, number>; agents: ScreenAgent[] };

const BAD = "#F87171";
const GOOD = "#34D399";
const TICK = { fill: "#94A3B8", fontSize: 11 };

function fmt(value: number | null | undefined, unit?: string) {
  if (value === null || value === undefined) return "N/A";
  if (unit === "ms") return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value)} ms`;
  if (unit === "%") return `${Math.round(value)} %`;
  return `${Math.round(value * 10) / 10}${unit ? ` ${unit}` : ""}`;
}

/** Lo que "comparte en pantalla" un agente mientras habla: su gráfico y los hallazgos clave. */
export function SharedScreen({ agent, overview }: { agent: ScreenAgent | null; overview: ScreenOverview | null }) {
  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden rounded-xl bg-[#0F1731] ring-1 ring-white/10">
      <div className="flex items-center gap-2 border-b border-white/10 px-4 py-2 text-xs text-slate-300">
        <MonitorUp size={14} style={{ color: agent?.color ?? "#5C58FF" }} />
        {agent ? (
          <span>
            <b style={{ color: agent.color }}>{agent.name}</b> está presentando: {agent.visual?.title ?? "análisis"}
          </span>
        ) : (
          <span><b className="text-indigo-300">Z-Gate</b> está presentando: resumen de la reunión</span>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {agent ? <AgentSlide agent={agent} /> : overview ? <OverviewSlide data={overview} /> : null}
      </div>
    </div>
  );
}

function AgentSlide({ agent }: { agent: ScreenAgent }) {
  const visual = agent.visual;
  const empty = !visual || (!visual.items.length && !(visual.rules ?? []).length);
  return (
    <div className="flex h-full flex-col gap-3">
      <h2 className="text-base font-semibold leading-snug text-white sm:text-lg">{agent.headline}</h2>
      <div className="min-h-[11rem] flex-1">
        {empty ? (
          <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-white/15 text-sm text-slate-400">Sin datos medidos para este gráfico.</div>
        ) : visual.kind === "bars" ? (
          <Bars visual={visual} agentId={agent.id} color={agent.color} />
        ) : visual.kind === "ranking" ? (
          <Ranking visual={visual} color={agent.color} />
        ) : visual.kind === "verdict" ? (
          <Verdict visual={visual} />
        ) : (
          <Pair visual={visual} />
        )}
      </div>
      <ul className="space-y-1 text-xs text-slate-300 sm:text-sm">
        {agent.findings.filter((f) => f !== agent.headline).slice(0, 3).map((finding) => (
          <li key={finding} className="flex gap-2">
            <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full" style={{ backgroundColor: agent.color }} />
            {finding}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Bars({ visual, agentId, color }: { visual: Visual; agentId: string; color: string }) {
  const data = visual.items.map((item) => ({ ...item, value: item.value ?? 0 }));
  // Stress: rojo si supera el p95 objetivo. Chaos: rojo si queda bajo el éxito objetivo.
  const bad = (value: number) => (visual.target === undefined ? false : agentId === "stress" ? value > visual.target : value < visual.target);
  return (
    <ResponsiveContainer width="100%" height="100%" minHeight={176}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
        <XAxis dataKey="label" tick={TICK} interval={0} angle={data.length > 5 ? -20 : 0} textAnchor={data.length > 5 ? "end" : "middle"} height={data.length > 5 ? 48 : 24} />
        <YAxis
          tick={TICK}
          width={48}
          tickFormatter={(v: number) => fmt(v, visual.unit)}
          // Que la línea de objetivo siempre entre en el gráfico, aunque todas las barras queden lejos.
          domain={[0, (dataMax: number) => Math.ceil(Math.max(dataMax, visual.target ?? 0) * 1.1)]}
        />
        <Tooltip
          cursor={{ fill: "rgba(255,255,255,0.05)" }}
          contentStyle={{ background: "#0B1020", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 8, color: "#E2E8F0" }}
          formatter={(v: number) => [fmt(v, visual.unit), visual.unit === "%" ? "éxito" : "p95"]}
        />
        {visual.target !== undefined ? <ReferenceLine y={visual.target} stroke={GOOD} strokeDasharray="4 3" label={{ value: `objetivo ${fmt(visual.target, visual.unit)}`, fill: GOOD, fontSize: 10, position: "insideTopRight" }} /> : null}
        <Bar dataKey="value" radius={[4, 4, 0, 0]} isAnimationActive>
          {data.map((item) => (
            <Cell key={item.label} fill={bad(item.value) ? BAD : color} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function Ranking({ visual, color }: { visual: Visual; color: string }) {
  const max = Math.max(...visual.items.map((item) => item.value ?? 0), 1);
  return (
    <ul className="space-y-2">
      {visual.items.map((item) => (
        <li key={item.label}>
          <div className="mb-1 flex justify-between text-xs text-slate-300">
            <span className="font-mono">{item.label}</span>
            <span>{item.value} {visual.unit}</span>
          </div>
          <div className="h-2.5 overflow-hidden rounded-full bg-white/10">
            <div className="h-full rounded-full transition-all duration-700" style={{ width: `${((item.value ?? 0) / max) * 100}%`, backgroundColor: color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function Verdict({ visual }: { visual: Visual }) {
  const tone: Record<string, string> = { PASS: "text-emerald-300", FAIL: "text-rose-300", INCONCLUSIVE: "text-amber-300" };
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-2 text-center">
        {visual.items.map((item) => (
          <div key={item.label} className="rounded-lg bg-white/5 p-3">
            <p className={`text-3xl font-semibold ${tone[item.label] ?? ""}`}>{item.value ?? 0}</p>
            <p className="text-[11px] text-slate-400">{item.label}</p>
          </div>
        ))}
      </div>
      {visual.rules?.length ? (
        <div>
          <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">Reglas que más fallan</p>
          <ul className="space-y-1 text-sm">
            {visual.rules.map((rule) => (
              <li key={rule.label} className="flex justify-between rounded-md bg-rose-500/10 px-2 py-1 text-rose-200">
                <span className="font-mono text-xs">{rule.label}</span>
                <span>{rule.value}×</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function Pair({ visual }: { visual: Visual }) {
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-[1fr_auto_auto] gap-x-4 gap-y-1 text-[11px] uppercase tracking-wide text-slate-400">
        <span />
        <span className="text-right">Base</span>
        <span className="text-right">Candidato</span>
        <span />
        <span className="max-w-[9rem] truncate text-right normal-case text-slate-300">{visual.base}</span>
        <span className="max-w-[9rem] truncate text-right normal-case text-slate-300">{visual.candidate}</span>
      </div>
      {visual.items.map((item) => {
        const known = item.base !== null && item.base !== undefined && item.candidate !== null && item.candidate !== undefined;
        const better = known && (item.higher_is_better ? item.candidate! > item.base! : item.candidate! < item.base!);
        const same = known && item.candidate === item.base;
        return (
          <div key={item.label} className="grid grid-cols-[1fr_auto_auto] items-center gap-x-4 rounded-lg bg-white/5 px-3 py-2">
            <span className="text-sm text-slate-200">{item.label}</span>
            <span className="text-right text-sm text-slate-400">{fmt(item.base, item.unit)}</span>
            <span className={`flex items-center justify-end gap-1 text-right text-base font-semibold ${!known || same ? "text-slate-200" : better ? "text-emerald-300" : "text-rose-300"}`}>
              {known && !same ? (item.candidate! > item.base! ? <ArrowUp size={14} /> : <ArrowDown size={14} />) : null}
              {fmt(item.candidate, item.unit)}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function OverviewSlide({ data }: { data: ScreenOverview }) {
  const gateTotal = Object.values(data.gate).reduce((a, b) => a + b, 0);
  return (
    <div className="space-y-4">
      <h2 className="text-base font-semibold text-white sm:text-lg">{data.overview}</h2>
      <div className="grid grid-cols-3 gap-2 text-center">
        <Big label="Ejecuciones" value={String(data.runs_total)} />
        <Big label="Éxito medio" value={data.mean_success === null ? "N/A" : `${Math.round(data.mean_success * 100)} %`} />
        <Big label="Gate PASS" value={`${data.gate.PASS ?? 0}/${gateTotal}`} />
      </div>
      <ul className="space-y-2">
        {data.agents.map((agent) => (
          <li key={agent.id} className="flex items-center gap-3 rounded-lg bg-white/5 p-2">
            <img src={`/agents/${agent.photo}`} alt="" className="h-9 w-9 shrink-0 rounded-full object-cover" />
            <p className="text-sm text-slate-200"><b style={{ color: agent.color }}>{agent.name}:</b> {agent.headline}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Big({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-white/5 p-3">
      <p className="text-2xl font-semibold text-white">{value}</p>
      <p className="text-[11px] text-slate-400">{label}</p>
    </div>
  );
}
