export const toolOrder = ["stress", "chaos", "blackbox", "gate", "compare", "demo"] as const;
export type ToolSlug = (typeof toolOrder)[number];

type ToolText = {
  name: string;
  summary: string;
  problem: string;
  does: string;
  inputs: string;
  outputs: string;
  example: string;
  limits: string;
  href: string;
};

export const toolText: Record<"es" | "en", Record<ToolSlug, ToolText>> = {
  es: {
    stress: {
      name: "Z-Stress",
      summary: "Carga concurrente y escenarios verificables.",
      problem: "Una sola llamada feliz no dice nada de la concurrencia ni del tiempo de cola.",
      does: "Lanza usuarios virtuales. Cada uno ejecuta una tarea a la vez. Mide éxito funcional, transporte, percentiles y throughput.",
      inputs: "Agente, escenarios, usuarios, ramp-up, duración o cantidad fija, timeout, semilla y presupuesto.",
      outputs: "Muestras, serie temporal, P50/P95/P99 y errores agrupados. Los vacíos se muestran como N/A.",
      example: "30 tareas, 5 usuarios, modo fixed-count, semilla 42.",
      limits: "Un run activo. Tope local por defecto: 20 usuarios, 1000 tareas y 180 segundos.",
      href: "/app/stress",
    },
    chaos: {
      name: "Z-Chaos",
      summary: "Fallas controladas en las herramientas de la demo.",
      problem: "El agente se ve bien hasta que get_order responde 500 o tarda de más.",
      does: "Inyecta http_500, http_429, latencia, timeout o JSON inválido con una semilla reproducible y alcance de un solo run.",
      inputs: "Tipo, probabilidad, delay, semilla y si solo afecta al primer intento.",
      outputs: "La traza marca qué llamada fue alterada. El runner no inventa el efecto.",
      example: "http_500 al 30%, solo el primer intento, semilla 42.",
      limits: "Si el agente no declara chaos integrado, la opción queda bloqueada y se explica por qué.",
      href: "/app/chaos",
    },
    blackbox: {
      name: "Z-BlackBox",
      summary: "Trazas y spans reportados, no el razonamiento privado del modelo.",
      problem: "Sin una traza, un fallo funcional es solo un número.",
      does: "Muestra el árbol de spans, una cascada y un diagnóstico que separa hechos de hipótesis.",
      inputs: "trace_id, tipo de span o nombre de herramienta.",
      outputs: "Duración, intento, error, chaos aplicado y atributos ya redactados.",
      example: "Abrir la traza de un pedido que respondió processing en vez de shipped.",
      limits: "El replay solo repite escenarios sandbox de lectura.",
      href: "/app/blackbox",
    },
    gate: {
      name: "Z-Gate",
      summary: "Reglas de aceptación. No es una certificación.",
      problem: "Un porcentaje suelto no dice qué requisito falló.",
      does: "Evalúa cada regla habilitada como PASS, FAIL o NOT_EVALUATED y resume PASS, FAIL o INCONCLUSIVE.",
      inputs: "Muestras mínimas, cobertura, éxito funcional, P95, reintentos y costo si existe.",
      outputs: "Motivo, valor observado y umbral de cada regla.",
      example: "python scripts/gate.py --run-id ID --policy examples/gate_policy.json",
      limits: "Sin datos suficientes el resultado es inconcluso. El costo desconocido no se trata como cero.",
      href: "/app/gate",
    },
    compare: {
      name: "Z-Compare",
      summary: "Delta absoluto y relativo entre dos runs.",
      problem: "Dos demos seguidas no son comparables si cambió el agente, la semilla o el chaos.",
      does: "Advierte las diferencias de configuración y calcula el delta solo cuando hay datos en ambos lados.",
      inputs: "Run base y run candidato.",
      outputs: "Tabla de métricas y de escenarios. El relativo de una base cero es N/A.",
      example: "Baseline frágil contra recovery resiliente, misma semilla.",
      limits: "No compara costo ni percentiles si falta la población.",
      href: "/app/compare",
    },
    demo: {
      name: "Demo Lab",
      summary: "Baseline, chaos y recovery con el motor real.",
      problem: "Una captura previa no demuestra que el sistema mida.",
      does: "Ejecuta tres runs deterministas sobre la tienda ficticia y deja descargar el resultado de la sesión.",
      inputs: "Confirmación para borrar solo los runs del laboratorio.",
      outputs: "Tres ejecuciones medidas, comparación y gate.",
      example: "5 usuarios, 30 tareas, semilla 42, http_500 al 30% en el segundo y tercer paso.",
      limits: "El modo LLM no se simula. Sin clave, la consola dice que no está configurado.",
      href: "/app/demo",
    },
  },
  en: {
    stress: {
      name: "Z-Stress",
      summary: "Concurrent load and verifiable scenarios.",
      problem: "One happy call says nothing about concurrency or queue time.",
      does: "Launches virtual users. Each runs one task at a time. It measures functional success, transport, percentiles and throughput.",
      inputs: "Agent, scenarios, users, ramp-up, duration or fixed count, timeout, seed and budget.",
      outputs: "Samples, a time series, P50/P95/P99 and grouped errors. Missing values stay N/A.",
      example: "30 tasks, 5 users, fixed-count mode, seed 42.",
      limits: "One active run. Default local caps: 20 users, 1000 tasks and 180 seconds.",
      href: "/app/stress",
    },
    chaos: {
      name: "Z-Chaos",
      summary: "Controlled faults in the demo tools.",
      problem: "The agent looks fine until get_order returns 500 or stalls.",
      does: "Injects http_500, http_429, latency, timeout or invalid JSON with a reproducible seed, scoped to one run.",
      inputs: "Type, probability, delay, seed and whether only the first attempt is affected.",
      outputs: "The trace records which call was altered. The runner does not invent the effect.",
      example: "http_500 at 30%, first attempt only, seed 42.",
      limits: "If the agent does not declare integrated chaos, the option stays blocked and the reason is shown.",
      href: "/app/chaos",
    },
    blackbox: {
      name: "Z-BlackBox",
      summary: "Reported traces and spans, not private model reasoning.",
      problem: "Without a trace, a functional failure is only a number.",
      does: "Shows the span tree, a waterfall and a diagnosis that separates facts from hypotheses.",
      inputs: "trace_id, span type or tool name.",
      outputs: "Duration, attempt, error, applied chaos and already redacted attributes.",
      example: "Open the trace of an order that answered processing instead of shipped.",
      limits: "Replay only repeats read-only sandbox scenarios.",
      href: "/app/blackbox",
    },
    gate: {
      name: "Z-Gate",
      summary: "Acceptance rules. Not a certification.",
      problem: "A loose percentage does not say which requirement failed.",
      does: "Scores each enabled rule as PASS, FAIL or NOT_EVALUATED and summarizes PASS, FAIL or INCONCLUSIVE.",
      inputs: "Minimum samples, coverage, functional success, P95, retries and cost when it exists.",
      outputs: "Reason, observed value and threshold for each rule.",
      example: "python scripts/gate.py --run-id ID --policy examples/gate_policy.json",
      limits: "Missing data makes the result inconclusive. Unknown cost is not treated as zero.",
      href: "/app/gate",
    },
    compare: {
      name: "Z-Compare",
      summary: "Absolute and relative delta between two runs.",
      problem: "Two demos in a row are not comparable if the agent, seed or chaos changed.",
      does: "Warns about configuration differences and computes a delta only when both sides have data.",
      inputs: "Baseline run and candidate run.",
      outputs: "Metric and scenario tables. A relative delta with a zero baseline is N/A.",
      example: "Fragile baseline versus resilient recovery, same seed.",
      limits: "It does not compare cost or percentiles without a population.",
      href: "/app/compare",
    },
    demo: {
      name: "Demo Lab",
      summary: "Baseline, chaos and recovery on the real engine.",
      problem: "A previous screenshot does not prove the system measures.",
      does: "Runs three deterministic tests against the fictional store and lets you download the session.",
      inputs: "Confirmation to delete only the lab runs.",
      outputs: "Three measured runs, a comparison and a gate.",
      example: "5 users, 30 tasks, seed 42, http_500 at 30% on the second and third steps.",
      limits: "LLM mode is not simulated. Without a key, the console says it is not configured.",
      href: "/app/demo",
    },
  },
};
