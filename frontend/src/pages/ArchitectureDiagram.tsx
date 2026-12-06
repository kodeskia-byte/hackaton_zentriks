import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowDown, ArrowRight, Bot, Database, ExternalLink, Globe, Monitor, Pause, PhoneCall, Play, Server, Video, Wrench, type LucideIcon } from "lucide-react";

/**
 * Diagrama interactivo de cómo funciona la plataforma: los 5 robots Z, los servidores que
 * los sostienen y el sistema que se prueba. Cada nodo explica qué hace, qué recibe y qué entrega.
 */

type NodeId = "console" | "api" | "db" | "meeting" | "alerts" | "stress" | "chaos" | "blackbox" | "gate" | "compare" | "agent" | "tools" | "web";

type DiagramNode = {
  id: NodeId;
  title: string;
  subtitle: string;
  color: string;
  photo?: string;
  icon?: LucideIcon;
  what: string;
  how: string[];
  inputs: string[];
  outputs: string[];
  related: NodeId[];
  to?: string;
  step?: number;
};

const NODES: Record<NodeId, DiagramNode> = {
  console: {
    id: "console",
    title: "Consola web",
    subtitle: "React · puerto 5173",
    color: "#1B17FF",
    icon: Monitor,
    what: "Donde configuras las pruebas y ves los resultados. No ejecuta pruebas: le pide todo a la API.",
    how: ["Eliges agente, escenarios y tipo de prueba.", "Lanza la ejecución en la API.", "Recibe el avance en vivo por WebSocket y muestra métricas, trazas y veredictos."],
    inputs: ["Tus decisiones: qué agente, cuánta carga, qué fallas."],
    outputs: ["Gráficos en vivo, tablas de ejecuciones, detalle de cada tarea."],
    related: ["api"],
    to: "/app/demo",
  },
  api: {
    id: "api",
    title: "API Zentral Agent",
    subtitle: "FastAPI · puerto 8000",
    color: "#06163B",
    icon: Server,
    what: "El cerebro de la plataforma. Coordina a los 5 robots, mide cada tarea y guarda todo.",
    how: [
      "Motor de carga asíncrono: usuarios virtuales concurrentes con rampa y límite de tareas.",
      "Evalúa cada respuesta contra lo esperado (éxito funcional, no solo HTTP 200).",
      "Publica eventos en vivo por WebSocket y permite varias ejecuciones en paralelo.",
    ],
    inputs: ["Pedidos de la consola, del SDK o de CI.", "Spans que envía el agente (ingesta con secreto)."],
    outputs: ["Métricas (p50, p95, p99, throughput, éxito).", "Veredictos del gate, exportación JSON/CSV y webhooks firmados."],
    related: ["console", "db", "stress", "chaos", "blackbox", "gate", "compare", "meeting", "alerts"],
  },
  db: {
    id: "db",
    title: "Base de datos",
    subtitle: "SQLite local",
    color: "#64748B",
    icon: Database,
    what: "Memoria de la plataforma. Todo queda en tu equipo o tu intranet, sin salir a internet.",
    how: ["Guarda agentes, escenarios y políticas.", "Registra cada ejecución, cada tarea (muestra) y cada span de traza.", "Permite comparar y reanalizar después."],
    inputs: ["Resultados y trazas que escribe la API."],
    outputs: ["Historial completo para BlackBox, Gate, Compare y la sala de agentes."],
    related: ["api", "blackbox", "compare", "meeting"],
  },
  meeting: {
    id: "meeting",
    title: "Sala de agentes",
    subtitle: "Voz ElevenLabs · PDF",
    color: "#7C3AED",
    icon: Video,
    what: "Una reunión estilo Meet donde los 5 robots explican los resultados en voz alta.",
    how: ["Analiza las últimas ejecuciones, gates y trazas.", "Cada robot presenta su gráfico; respondes preguntas por micrófono o chat.", "Genera el informe PDF con recomendaciones y la transcripción."],
    inputs: ["Historial de ejecuciones y tus preguntas."],
    outputs: ["Explicación hablada, recomendaciones priorizadas e informe PDF."],
    related: ["api", "db", "stress", "chaos", "blackbox", "gate", "compare"],
    to: "/app/meeting",
  },
  alerts: {
    id: "alerts",
    title: "Alertas",
    subtitle: "Twilio · ElevenLabs",
    color: "#F59E0B",
    icon: PhoneCall,
    what: "Si una prueba falla, llama por teléfono a la persona de guardia y le lee el resumen.",
    how: ["Se dispara con gate FAIL, error alto o p95 sobre el umbral.", "Respeta cooldown por agente y un tope de llamadas por hora.", "El número sale solo de la configuración: ningún endpoint lo acepta."],
    inputs: ["Veredicto del gate y métricas del run."],
    outputs: ["Llamada con las cifras reales y registro del evento."],
    related: ["api", "gate"],
    to: "/app/settings",
  },
  stress: {
    id: "stress",
    title: "Z-Stress",
    subtitle: "Carga real",
    color: "#3B82F6",
    photo: "z-stress.jpg",
    step: 1,
    what: "Somete al agente a usuarios concurrentes para ver si responde bien y a tiempo bajo presión.",
    how: ["Envía tareas reales al agente (POST /invoke) con varios usuarios virtuales a la vez.", "Mide la latencia de cada tarea y si la respuesta fue la correcta.", "Calcula percentiles y throughput en vivo."],
    inputs: ["Agente, escenarios, usuarios virtuales, rampa y cantidad de tareas."],
    outputs: ["p50, p95, p99, tareas por segundo y % de éxito funcional."],
    related: ["api", "agent", "gate"],
    to: "/app/stress",
  },
  chaos: {
    id: "chaos",
    title: "Z-Chaos",
    subtitle: "Fallas controladas",
    color: "#EF4444",
    photo: "z-chaos.jpg",
    step: 2,
    what: "Rompe a propósito las herramientas del agente para ver si se recupera o se cae.",
    how: ["Inyecta errores HTTP 500, latencia o timeouts en las herramientas.", "La falla es determinista: misma semilla = mismas fallas, para comparar de forma justa.", "Aislada por ejecución: dos pruebas a la vez no se contaminan."],
    inputs: ["Tipo de falla, probabilidad y semilla."],
    outputs: ["% de éxito bajo fallas y cuántos reintentos hizo el agente."],
    related: ["api", "tools", "agent", "compare"],
    to: "/app/chaos",
  },
  blackbox: {
    id: "blackbox",
    title: "Z-BlackBox",
    subtitle: "Caja negra",
    color: "#0EA5E9",
    photo: "z-blackbox.jpg",
    step: 3,
    what: "Graba cada paso de cada tarea y explica dónde y por qué falló.",
    how: ["El agente reporta spans: cada llamada a una herramienta, su duración y su error.", "Reconstruye el árbol de la tarea en orden.", "Separa hechos medidos de hipótesis y sugiere qué revisar."],
    inputs: ["Spans del agente y muestras de cada tarea."],
    outputs: ["Línea de tiempo de la tarea, error dominante y diagnóstico."],
    related: ["api", "agent", "db"],
    to: "/app/blackbox",
  },
  gate: {
    id: "gate",
    title: "Z-Gate",
    subtitle: "Veredicto",
    color: "#22C55E",
    photo: "z-gate.jpg",
    step: 4,
    what: "Decide con reglas claras si el agente está listo para producción.",
    how: ["Aplica una política: mínimo de tareas, éxito funcional, p95 máximo, costo, reintentos.", "Distingue FAIL (no cumple) de INCONCLUSIVE (faltan datos).", "Se puede usar en CI: el comando devuelve 0, 1 o 2."],
    inputs: ["Métricas de la ejecución y la política elegida."],
    outputs: ["PASS / FAIL / INCONCLUSIVE con la razón de cada regla."],
    related: ["api", "stress", "alerts"],
    to: "/app/gate",
  },
  compare: {
    id: "compare",
    title: "Z-Compare",
    subtitle: "Antes vs. después",
    color: "#8B5CF6",
    photo: "z-compare.jpg",
    step: 5,
    what: "Compara dos versiones del agente y dice cuál es mejor y por cuánto.",
    how: ["Toma una ejecución base y una candidata.", "Calcula la diferencia en éxito, latencia y throughput.", "Marca en verde lo que mejoró y en rojo lo que empeoró."],
    inputs: ["Dos ejecuciones: base y candidata."],
    outputs: ["Deltas por métrica y recomendación de qué versión promover."],
    related: ["api", "db", "chaos"],
    to: "/app/compare",
  },
  agent: {
    id: "agent",
    title: "Agente bajo prueba",
    subtitle: "Tu agente de IA · 8081 en la demo",
    color: "#0F766E",
    icon: Bot,
    what: "El agente de IA que quieres llevar a producción. En la demo hay uno frágil y uno resiliente.",
    how: ["Recibe cada tarea por HTTP con un contrato JSON simple.", "Usa sus herramientas para resolverla (consultar pedidos, stock).", "Responde y reporta sus spans a la API."],
    inputs: ["Tareas de Z-Stress con escenario, semilla y run_id."],
    outputs: ["Respuesta de la tarea y trazas de cada paso."],
    related: ["stress", "tools", "blackbox", "chaos"],
    to: "/app/agents",
  },
  tools: {
    id: "tools",
    title: "Herramientas",
    subtitle: "APIs internas · 8082 en la demo",
    color: "#B45309",
    icon: Wrench,
    what: "Las APIs que usa el agente: pedidos, inventario. Aquí es donde Z-Chaos inyecta las fallas.",
    how: ["Atienden las llamadas del agente (get_order, get_inventory).", "Si la ejecución tiene caos activo, fallan según la semilla.", "El agente frágil se cae; el resiliente reintenta con backoff."],
    inputs: ["Llamadas del agente con el run_id de la prueba."],
    outputs: ["Datos reales o la falla inyectada."],
    related: ["agent", "chaos"],
  },
  web: {
    id: "web",
    title: "Sitio web real",
    subtitle: "Playwright",
    color: "#0891B2",
    icon: Globe,
    what: "Prueba flujos de navegador de punta a punta: catálogo, carrito, checkout, chat y búsqueda.",
    how: ["Un navegador automático sigue los pasos definidos en YAML.", "Política de solo lectura: no compra ni envía formularios reales.", "Guarda capturas y traza de cada paso; la terminal web muestra la salida en vivo."],
    inputs: ["Definición del flujo y URL del sitio."],
    outputs: ["Ejecución con cada paso OK/falla, capturas y duración."],
    related: ["api", "console"],
    to: "/app/terminal",
  },
};

const LANES: { title: string; hint: string; nodes: NodeId[]; pipeline?: boolean }[] = [
  { title: "Plataforma", hint: "Dónde trabajas y dónde queda guardado todo", nodes: ["console", "api", "db", "meeting", "alerts"] },
  { title: "Robots Z", hint: "Los 5 especialistas, en el orden en que actúan", nodes: ["stress", "chaos", "blackbox", "gate", "compare"], pipeline: true },
  { title: "Sistema bajo prueba", hint: "Lo que se pone a prueba", nodes: ["agent", "tools", "web"] },
];

// Recorrido guiado: la historia de una prueba de punta a punta.
const TOUR: NodeId[] = ["console", "api", "stress", "agent", "tools", "chaos", "blackbox", "db", "gate", "compare", "meeting"];

export function ArchitectureDiagram() {
  const [selected, setSelected] = useState<NodeId>("api");
  const [touring, setTouring] = useState(false);

  useEffect(() => {
    if (!touring) return;
    const id = window.setInterval(() => {
      setSelected((current) => TOUR[(TOUR.indexOf(current) + 1) % TOUR.length]);
    }, 4500);
    return () => window.clearInterval(id);
  }, [touring]);

  const node = NODES[selected];
  const related = new Set<NodeId>([selected, ...node.related]);

  function pick(id: NodeId) {
    setTouring(false);
    setSelected(id);
  }

  function toggleTour() {
    if (!touring) setSelected(TOUR[0]);
    setTouring((value) => !value);
  }

  return (
    <section className="rounded-card border border-line bg-white p-4 shadow-card sm:p-5" aria-labelledby="arch-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="arch-title" className="font-display text-xl font-semibold">Cómo funciona Zentral Agent</h2>
          <p className="mt-1 text-sm text-muted">Haz clic en un robot o en un servidor para ver qué hace, qué recibe y qué entrega.</p>
        </div>
        <button
          type="button"
          onClick={toggleTour}
          className="inline-flex items-center gap-2 rounded-full border border-accent/30 px-3 py-1.5 text-sm font-semibold text-accent hover:bg-ice"
          aria-pressed={touring}
        >
          {touring ? <Pause size={15} /> : <Play size={15} />}
          {touring ? "Pausar recorrido" : "Recorrido guiado"}
        </button>
      </div>

      <div className="mt-4 space-y-1">
        {LANES.map((lane, index) => (
          <div key={lane.title}>
            <div className="rounded-xl border border-dashed border-line bg-ice/40 p-3">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">
                {lane.title} <span className="font-normal normal-case tracking-normal">· {lane.hint}</span>
              </p>
              <div className={`mt-2 flex flex-wrap items-stretch gap-2 ${lane.pipeline ? "lg:flex-nowrap" : ""}`}>
                {lane.nodes.map((id, position) => (
                  <div key={id} className="flex flex-1 basis-[9.5rem] items-center gap-1.5">
                    <NodeButton node={NODES[id]} active={selected === id} dimmed={!related.has(id)} onClick={() => pick(id)} />
                    {lane.pipeline && position < lane.nodes.length - 1 ? <ArrowRight size={16} className="hidden shrink-0 text-muted lg:block" aria-hidden /> : null}
                  </div>
                ))}
              </div>
            </div>
            {index < LANES.length - 1 ? (
              <p className="flex items-center justify-center gap-1.5 py-1 text-[11px] text-muted">
                <ArrowDown size={13} aria-hidden />
                {index === 0 ? "La API coordina a los robots y guarda lo que miden" : "Los robots prueban tu sistema real"}
              </p>
            ) : null}
          </div>
        ))}
      </div>

      <NodeDetail node={node} onPick={pick} />
    </section>
  );
}

function NodeButton({ node, active, dimmed, onClick }: { node: DiagramNode; active: boolean; dimmed: boolean; onClick: () => void }) {
  const Icon = node.icon;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      aria-label={`${node.title}: ${node.subtitle}`}
      title={node.what}
      className={`relative flex w-full min-w-0 items-center gap-2.5 rounded-xl border bg-white px-2.5 py-2 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-card ${
        active ? "shadow-card" : "border-line"
      } ${dimmed ? "opacity-45" : "opacity-100"}`}
      style={active ? { borderColor: node.color, boxShadow: `0 0 0 2px ${node.color}33` } : undefined}
    >
      {node.step ? (
        <span className="absolute -left-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-bold text-white" style={{ backgroundColor: node.color }}>
          {node.step}
        </span>
      ) : null}
      {node.photo ? (
        <img src={`/agents/${node.photo}`} alt="" className="h-10 w-10 shrink-0 rounded-lg object-cover ring-2" style={{ ["--tw-ring-color" as string]: node.color }} />
      ) : Icon ? (
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-white" style={{ backgroundColor: node.color }}>
          <Icon size={19} aria-hidden />
        </span>
      ) : null}
      <span className="min-w-0">
        <span className="block truncate text-sm font-semibold text-ink">{node.title}</span>
        <span className="block truncate text-[11px] text-muted">{node.subtitle}</span>
      </span>
    </button>
  );
}

function NodeDetail({ node, onPick }: { node: DiagramNode; onPick: (id: NodeId) => void }) {
  const Icon = node.icon;
  return (
    <div className="mt-4 rounded-xl border p-4" style={{ borderColor: `${node.color}55`, background: `linear-gradient(135deg, ${node.color}0D, transparent 60%)` }} aria-live="polite">
      <div className="flex flex-wrap items-center gap-3">
        {node.photo ? (
          <img src={`/agents/${node.photo}`} alt={node.title} className="h-16 w-16 rounded-xl object-cover shadow-card" />
        ) : Icon ? (
          <span className="flex h-14 w-14 items-center justify-center rounded-xl text-white shadow-card" style={{ backgroundColor: node.color }}>
            <Icon size={26} aria-hidden />
          </span>
        ) : null}
        <div className="min-w-0 flex-1">
          <h3 className="font-display text-lg font-semibold" style={{ color: node.color }}>
            {node.step ? `${node.step}. ` : ""}
            {node.title}
          </h3>
          <p className="text-sm text-ink">{node.what}</p>
        </div>
        {node.to ? (
          <Link to={node.to} className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-semibold text-white" style={{ backgroundColor: node.color }}>
            Abrir <ExternalLink size={14} aria-hidden />
          </Link>
        ) : null}
      </div>
      <div className="mt-4 grid gap-4 md:grid-cols-3">
        <DetailList title="Cómo funciona" items={node.how} color={node.color} ordered />
        <DetailList title="Qué recibe" items={node.inputs} color={node.color} />
        <DetailList title="Qué entrega" items={node.outputs} color={node.color} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-1.5 text-xs">
        <span className="text-muted">Se conecta con:</span>
        {node.related.map((id) => (
          <button key={id} type="button" onClick={() => onPick(id)} className="rounded-full border border-line bg-white px-2 py-0.5 font-medium hover:border-accent/40" style={{ color: NODES[id].color }}>
            {NODES[id].title}
          </button>
        ))}
      </div>
    </div>
  );
}

function DetailList({ title, items, color, ordered = false }: { title: string; items: string[]; color: string; ordered?: boolean }) {
  return (
    <div>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-muted">{title}</p>
      <ul className="mt-1.5 space-y-1.5 text-sm text-ink">
        {items.map((item, index) => (
          <li key={item} className="flex gap-2">
            {ordered ? (
              <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[10px] font-bold text-white" style={{ backgroundColor: color }}>
                {index + 1}
              </span>
            ) : (
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full" style={{ backgroundColor: color }} />
            )}
            <span>{item}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
