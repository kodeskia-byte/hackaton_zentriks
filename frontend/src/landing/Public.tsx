import { Menu, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, Outlet, useParams } from "react-router-dom";
import { api, type Health } from "../api/client";
import { Logo } from "../components/Logo";
import { Button } from "../components/ui";
import { useI18n } from "../i18n/I18n";
import { toolOrder, toolText, type ToolSlug } from "./content";

const links = [
  { to: "/#product", key: "product" },
  { to: "/tools", key: "tools" },
  { to: "/#how", key: "how" },
  { to: "/docs", key: "docs" },
] as const;

export function PublicLayout() {
  const { t, lang, setLang } = useI18n();
  const [open, setOpen] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    api<Health>("/api/v1/health")
      .then((value) => {
        setHealth(value);
        setOffline(false);
      })
      .catch(() => setOffline(true));
  }, []);
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-[#E6EEF8] bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-2 px-4">
          <Link to="/" aria-label="Zentral Agent">
            <Logo />
          </Link>
          <nav className="hidden items-center gap-6 text-sm font-semibold text-muted md:flex">
            {links.map((link) => (
              <a key={link.key} href={link.to} className="hover:text-accent">
                {t.nav[link.key]}
              </a>
            ))}
          </nav>
          <div className="hidden items-center gap-3 md:flex">
            <LangSwitch lang={lang} setLang={setLang} />
            <Link to="/app">
              <Button>{t.nav.open}</Button>
            </Link>
          </div>
          <button className="rounded-xl border border-line p-2 md:hidden" aria-label={open ? t.nav.close : t.nav.menu} onClick={() => setOpen((value) => !value)}>
            {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
        {open ? (
          <div className="space-y-3 border-t border-line px-4 py-4 md:hidden">
            {links.map((link) => (
              <a key={link.key} href={link.to} className="block font-semibold" onClick={() => setOpen(false)}>
                {t.nav[link.key]}
              </a>
            ))}
            <LangSwitch lang={lang} setLang={setLang} />
            <Link to="/app" onClick={() => setOpen(false)}>
              <Button className="w-full">{t.nav.open}</Button>
            </Link>
          </div>
        ) : null}
      </header>
      <Outlet />
      <footer className="border-t border-[#E6EEF8] px-4 py-8 text-sm text-[#7A8699]">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <Logo />
            <p className="mt-2 max-w-sm">{t.footer.note}</p>
          </div>
          <div className="flex flex-wrap gap-4 sm:gap-6">
            <Link to="/tools">{t.nav.tools}</Link>
            <Link to="/docs">{t.nav.docs}</Link>
            <Link to="/app/demo">Demo Lab</Link>
          </div>
          <div>
            <p>
              {t.footer.backend}: {offline ? "offline" : health?.status ?? "…"}
            </p>
            <p>
              {t.footer.version}: {health?.version ?? "0.1.0"}
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
}

function LangSwitch({ lang, setLang }: { lang: "es" | "en"; setLang: (lang: "es" | "en") => void }) {
  return (
    <div className="inline-flex rounded-full border border-line bg-white p-1 text-xs font-bold">
      {(["es", "en"] as const).map((item) => (
        <button key={item} className={`rounded-full px-2 py-1 uppercase ${lang === item ? "bg-accent text-white" : "text-muted"}`} onClick={() => setLang(item)}>
          {item}
        </button>
      ))}
    </div>
  );
}

export function HomePage() {
  const { t, lang } = useI18n();
  const tools = toolText[lang];
  const [node, setNode] = useState(0);
  const nodes = [
    { name: "Agent", text: lang === "es" ? "Contrato HTTP JSON." : "HTTP JSON contract." },
    { name: "Tools", text: lang === "es" ? "Lecturas ficticias de pedidos y stock." : "Fictional order and stock reads." },
    { name: "Stress", text: lang === "es" ? "Usuarios virtuales, una tarea a la vez." : "Virtual users, one task at a time." },
    { name: "Fault", text: lang === "es" ? "Chaos solo en tools-demo." : "Chaos only inside tools-demo." },
    { name: "Gate", text: lang === "es" ? "PASS, FAIL o INCONCLUSIVE." : "PASS, FAIL or INCONCLUSIVE." },
  ];
  return (
    <main>
      <section id="product" className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-12 sm:py-16 sm:grid-cols-2">
        <div>
          <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.hero.eyebrow}</p>
          <h1 className="mt-3 font-display text-2xl sm:text-3xl font-semibold leading-tight text-ink sm:text-4xl md:text-5xl">{t.hero.title}</h1>
          <p className="mt-4 max-w-xl text-lg text-muted">{t.hero.subtitle}</p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link to="/app/demo">
              <Button>{t.hero.primary}</Button>
            </Link>
            <a href="#tools">
              <Button variant="ghost">{t.hero.secondary}</Button>
            </a>
          </div>
        </div>
        <div className="rounded-card border border-line bg-white p-5 shadow-card">
          <p className="text-xs font-bold uppercase tracking-wide text-accent-soft">{t.hero.conceptual}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            {nodes.map((item, index) => (
              <button key={item.name} className={`rounded-full px-3 py-1.5 text-sm font-semibold ${node === index ? "bg-accent text-white" : "bg-ice text-ink"}`} onClick={() => setNode(index)}>
                {item.name}
              </button>
            ))}
          </div>
          <p className="mt-4 text-sm text-muted">{nodes[node].text}</p>
          <svg viewBox="0 0 420 90" className="mt-4 w-full" role="img" aria-label={t.hero.conceptual}>
            <path d="M40 45 H380" stroke="#DFE8F3" strokeWidth="2" />
            {nodes.map((item, index) => (
              <g key={item.name} onClick={() => setNode(index)} className="cursor-pointer">
                <circle cx={40 + index * 85} cy="45" r="16" fill={node === index ? "#1B17FF" : "#EFF7FF"} stroke="#1B17FF" />
                <text x={40 + index * 85} y="49" textAnchor="middle" fontSize="10" fill={node === index ? "#fff" : "#06163B"}>
                  {index + 1}
                </text>
              </g>
            ))}
          </svg>
          <pre className="mt-4 overflow-auto rounded-xl bg-navy p-3 text-xs text-ice">{`python -m venv .venv
.venv/bin/pip install -e ./sdk
# ${t.hero.snippet}`}</pre>
        </div>
      </section>
      <section className="mx-auto max-w-6xl px-4 py-8">
        <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.problem.eyebrow}</p>
        <h2 className="mt-2 font-display text-2xl sm:text-3xl font-semibold">{t.problem.title}</h2>
        <p className="mt-3 max-w-3xl text-muted">{t.problem.body}</p>
      </section>
      <section id="tools" className="mx-auto max-w-6xl px-4 py-8">
        <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.ecosystem.eyebrow}</p>
        <h2 className="mt-2 font-display text-2xl sm:text-3xl font-semibold">{t.ecosystem.title}</h2>
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {toolOrder.map((slug) => (
            <Link key={slug} to={slug === "demo" ? "/tools/demo" : `/tools/${slug}`} className="rounded-card border border-line bg-white p-5 shadow-card hover:border-accent/40">
              <h3 className="font-display text-xl font-semibold">{tools[slug].name}</h3>
              <p className="mt-2 text-sm text-muted">{tools[slug].summary}</p>
              <span className="mt-4 inline-block text-sm font-bold text-accent">{t.ecosystem.open} →</span>
            </Link>
          ))}
        </div>
      </section>
      <section id="how" className="mx-auto max-w-6xl px-4 py-8">
        <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.how.eyebrow}</p>
        <h2 className="mt-2 font-display text-2xl sm:text-3xl font-semibold">{t.how.title}</h2>
        <ol className="mt-6 grid gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5">
          {t.how.steps.map((step, index) => (
            <li key={step} className="rounded-card border border-line bg-white p-4">
              <span className="grid h-7 w-7 place-items-center rounded-full bg-accent/10 text-xs font-extrabold text-accent-soft">{index + 1}</span>
              <h3 className="mt-3 font-semibold">{step}</h3>
              <p className="mt-2 text-sm text-muted">{t.how.copy[index]}</p>
            </li>
          ))}
        </ol>
      </section>
      <section className="mx-auto max-w-6xl px-4 py-8">
        <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.caseStudy.eyebrow}</p>
        <h2 className="mt-2 font-display text-2xl sm:text-3xl font-semibold">{t.caseStudy.title}</h2>
        <p className="mt-3 max-w-3xl text-muted">{t.caseStudy.body}</p>
        <p className="mt-3 text-sm font-semibold text-accent">{t.caseStudy.tag}</p>
      </section>
      <section className="mx-auto grid max-w-6xl gap-6 px-4 py-8 sm:grid-cols-2">
        <div>
          <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.architecture.eyebrow}</p>
          <h2 className="mt-2 font-display text-2xl sm:text-3xl font-semibold">{t.architecture.title}</h2>
          <p className="mt-3 text-muted">{t.architecture.body}</p>
        </div>
        <svg viewBox="0 0 520 180" className="w-full rounded-card border border-line bg-white p-2" role="img" aria-label={t.architecture.title}>
          <rect x="16" y="60" width="90" height="48" rx="12" fill="#EFF7FF" stroke="#1B17FF" />
          <rect x="140" y="60" width="90" height="48" rx="12" fill="#EFF7FF" stroke="#1B17FF" />
          <rect x="264" y="60" width="90" height="48" rx="12" fill="#1B17FF" />
          <rect x="388" y="24" width="110" height="40" rx="12" fill="#fff" stroke="#DFE8F3" />
          <rect x="388" y="104" width="110" height="40" rx="12" fill="#fff" stroke="#DFE8F3" />
          <path d="M106 84 H140 M230 84 H264 M354 84 H388 M354 84 V124 H388" stroke="#0867F2" fill="none" />
          <text x="61" y="88" textAnchor="middle" fontSize="12" fill="#06163B">API</text>
          <text x="185" y="88" textAnchor="middle" fontSize="12" fill="#06163B">Runner</text>
          <text x="309" y="88" textAnchor="middle" fontSize="12" fill="#fff">Agent</text>
          <text x="443" y="48" textAnchor="middle" fontSize="12" fill="#06163B">Tools</text>
          <text x="443" y="128" textAnchor="middle" fontSize="12" fill="#06163B">Gate</text>
        </svg>
      </section>
      <section className="mx-auto max-w-6xl px-4 py-8">
        <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.dev.eyebrow}</p>
        <h2 className="mt-2 font-display text-2xl sm:text-3xl font-semibold">{t.dev.title}</h2>
        <p className="mt-3 max-w-3xl text-muted">{t.dev.body}</p>
        <pre className="mt-4 overflow-auto rounded-card bg-navy p-4 text-xs leading-relaxed text-ice">{`curl -s http://127.0.0.1:8000/api/v1/health

# POST /api/v1/runs
{
  "name": "Demo chaos",
  "agent_id": "demo-fragile",
  "scenario_ids": ["order_status", "inventory", "order_missing"],
  "mode": "fixed_count",
  "virtual_users": 5,
  "max_tasks": 30,
  "seed": 42
}`}</pre>
      </section>
      <section className="mx-auto max-w-6xl px-4 py-8">
        <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.usecases.eyebrow}</p>
        <h2 className="mt-2 font-display text-2xl sm:text-3xl font-semibold">{t.usecases.title}</h2>
        <ul className="mt-4 grid gap-3 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
          {t.usecases.items.map((item) => (
            <li key={item} className="rounded-card border border-line bg-white px-4 py-5 text-sm font-semibold">
              {item}
            </li>
          ))}
        </ul>
      </section>
      <section className="mx-auto max-w-6xl px-4 py-8">
        <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{t.security.eyebrow}</p>
        <h2 className="mt-2 font-display text-2xl sm:text-3xl font-semibold">{t.security.title}</h2>
        <p className="mt-3 max-w-3xl text-muted">{t.security.body}</p>
      </section>
      <section className="mx-auto mb-16 max-w-6xl px-4">
        <div className="rounded-card border border-line bg-white px-6 py-8 shadow-card sm:flex sm:items-center sm:justify-between">
          <div>
            <h2 className="font-display text-2xl sm:text-3xl font-semibold">{t.closing.title}</h2>
            <p className="mt-2 text-muted">{t.closing.body}</p>
          </div>
          <Link to="/app/demo" className="mt-4 inline-block md:mt-0">
            <Button>{t.closing.cta}</Button>
          </Link>
        </div>
      </section>
    </main>
  );
}

export function ToolsPage() {
  const { t, lang } = useI18n();
  const tools = toolText[lang];
  return (
    <main className="mx-auto max-w-6xl px-4 py-12">
      <h1 className="font-display text-3xl sm:text-4xl font-semibold">{t.toolsPage.title}</h1>
      <p className="mt-3 text-muted">{t.toolsPage.intro}</p>
      <div className="mt-8 grid gap-4 sm:grid-cols-2">
        {toolOrder.map((slug) => (
          <Link key={slug} to={`/tools/${slug}`} className="rounded-card border border-line bg-white p-5 shadow-card">
            <h2 className="font-display text-2xl font-semibold">{tools[slug].name}</h2>
            <p className="mt-2 text-sm text-muted">{tools[slug].summary}</p>
          </Link>
        ))}
      </div>
    </main>
  );
}

export function ToolDetailPage() {
  const { slug } = useParams();
  const { t, lang } = useI18n();
  const item = toolText[lang][slug as ToolSlug];
  if (!item) return <NotFoundPage />;
  const blocks = [
    [t.tool.problem, item.problem],
    [t.tool.does, item.does],
    [t.tool.inputs, item.inputs],
    [t.tool.outputs, item.outputs],
    [t.tool.example, item.example],
    [t.tool.limits, item.limits],
  ];
  return (
    <main className="mx-auto max-w-3xl px-4 py-12">
      <p className="text-xs font-extrabold uppercase tracking-[0.16em] text-accent-soft">{item.name}</p>
      <h1 className="mt-2 font-display text-3xl sm:text-4xl font-semibold">{item.summary}</h1>
      <div className="mt-8 space-y-4">
        {blocks.map(([title, body]) => (
          <section key={title} className="rounded-card border border-line bg-white p-5">
            <h2 className="font-semibold">{title}</h2>
            <p className="mt-2 text-sm text-muted">{body}</p>
          </section>
        ))}
      </div>
      <Link to={item.href} className="mt-6 inline-block">
        <Button>{t.tool.cta}</Button>
      </Link>
    </main>
  );
}

export function DocsPage() {
  const { t } = useI18n();
  return (
    <main className="mx-auto max-w-3xl px-4 py-12">
      <h1 className="font-display text-3xl sm:text-4xl font-semibold">{t.docs.title}</h1>
      <p className="mt-3 text-muted">{t.docs.intro}</p>
      <div className="mt-6 flex gap-3">
        <Link to="/docs/api">
          <Button variant="ghost">{t.docs.apiTitle}</Button>
        </Link>
        <Link to="/docs/sdk">
          <Button variant="ghost">{t.docs.sdkTitle}</Button>
        </Link>
      </div>
      <pre className="mt-6 overflow-auto rounded-card bg-navy p-4 text-xs text-ice">{`cp .env.example .env
docker compose up --build -d
python scripts/smoke_test.py`}</pre>
    </main>
  );
}

export function DocsApiPage() {
  const { t } = useI18n();
  return (
    <main className="mx-auto max-w-3xl px-4 py-12">
      <h1 className="font-display text-3xl sm:text-4xl font-semibold">{t.docs.apiTitle}</h1>
      <p className="mt-3 text-muted">Base <code>/api/v1</code>. OpenAPI en <code>/docs</code> del backend.</p>
      <pre className="mt-4 overflow-auto rounded-card bg-navy p-4 text-xs leading-relaxed text-ice">{`POST /invoke
{
  "run_id": "uuid",
  "trace_id": "uuid",
  "scenario_id": "order_status",
  "input": {"message": "Consulta el estado de ORD-1001", "order_id": "ORD-1001"},
  "mode": "deterministic",
  "variant": "fragile"
}`}</pre>
    </main>
  );
}

export function DocsSdkPage() {
  const { t } = useI18n();
  return (
    <main className="mx-auto max-w-3xl px-4 py-12">
      <h1 className="font-display text-3xl sm:text-4xl font-semibold">{t.docs.sdkTitle}</h1>
      <p className="mt-3 text-muted">{t.hero.snippet}</p>
      <pre className="mt-4 overflow-auto rounded-card bg-navy p-4 text-xs leading-relaxed text-ice">{`from zentriks_sdk import ZentriksClient

client = ZentriksClient("http://127.0.0.1:8000/api/v1/ingest/spans", "local-secret", "trace-id")
with client.span("get_order", "tool"):
    order = {"status": "shipped"}
client.flush()`}</pre>
    </main>
  );
}

export function NotFoundPage() {
  const { t } = useI18n();
  return (
    <main className="mx-auto max-w-xl px-4 py-24 text-center">
      <h1 className="font-display text-3xl sm:text-4xl font-semibold">{t.notFound.title}</h1>
      <p className="mt-3 text-muted">{t.notFound.body}</p>
      <Link to="/" className="mt-6 inline-block">
        <Button>{t.notFound.home}</Button>
      </Link>
    </main>
  );
}
