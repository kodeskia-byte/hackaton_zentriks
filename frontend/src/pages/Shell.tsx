import { Activity, Bell, Bot, ChevronDown, FlaskConical, GitCompare, Layers3, Menu, PanelLeftClose, PanelLeftOpen, Radar, Settings, ShieldCheck, SquareActivity, Terminal, Video, Waypoints, X, Zap } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, type Agent, type Health, type Page, type Run } from "../api/client";
import { Logo } from "../components/Logo";
import { useI18n } from "../i18n/I18n";
import { ApiKeyGate } from "../components/ApiKeyGate";

type NavKey = "overview" | "agents" | "scenarios" | "stress" | "chaos" | "runs" | "blackbox" | "gate" | "compare" | "demo" | "settings" | "terminal" | "meeting";
type NavItem = { to: string; icon: typeof Bot; key: NavKey; end?: boolean };
type Note = { id: string; title: string; body: string };

const items: NavItem[] = [
  { to: "/app", icon: SquareActivity, key: "overview", end: true },
  { to: "/app/demo", icon: FlaskConical, key: "demo" },
  { to: "/app/runs", icon: Waypoints, key: "runs" },
  { to: "/app/blackbox", icon: Radar, key: "blackbox" },
  { to: "/app/gate", icon: ShieldCheck, key: "gate" },
  { to: "/app/compare", icon: GitCompare, key: "compare" },
  { to: "/app/meeting", icon: Video, key: "meeting" },
];

const advancedItems: NavItem[] = [
  { to: "/app/agents", icon: Bot, key: "agents" },
  { to: "/app/scenarios", icon: Layers3, key: "scenarios" },
  { to: "/app/stress", icon: Zap, key: "stress" },
  { to: "/app/chaos", icon: Activity, key: "chaos" },
  { to: "/app/settings", icon: Settings, key: "settings" },
  { to: "/app/terminal", icon: Terminal, key: "terminal" },
];

const sectionLabel: Record<string, NavKey> = {
  demo: "demo",
  runs: "runs",
  blackbox: "blackbox",
  gate: "gate",
  compare: "compare",
  agents: "agents",
  scenarios: "scenarios",
  stress: "stress",
  chaos: "chaos",
  settings: "settings",
  terminal: "terminal",
  meeting: "meeting",
};

export function Shell() {
  const { t, lang, setLang } = useI18n();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => window.localStorage.getItem("zentriks-sidebar") === "collapsed");
  const [health, setHealth] = useState<Health | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [notesOpen, setNotesOpen] = useState(false);
  const seen = useRef<Map<string, string> | null>(null);
  const healthWasOk = useRef(false);

  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    window.localStorage.setItem("zentriks-sidebar", collapsed ? "collapsed" : "open");
  }, [collapsed]);
  useEffect(() => {
    api<Page<Agent>>("/api/v1/agents")
      .then((page) => setAgents(page.items))
      .catch(() => setAgents([]));
  }, [location.pathname]);

  useEffect(() => {
    const tick = async () => {
      try {
        const next = await api<Health>("/api/v1/health");
        setHealth(next);
        healthWasOk.current = next.status === "ok";
        const runs = await api<Page<Run>>("/api/v1/runs?limit=8");
        if (seen.current === null) {
          seen.current = new Map(runs.items.map((run) => [run.id, run.status]));
          return;
        }
        const fresh: Note[] = [];
        for (const run of runs.items) {
          const previous = seen.current.get(run.id);
          seen.current.set(run.id, run.status);
          if (previous && previous !== run.status && ["completed", "failed", "cancelled"].includes(run.status)) {
            fresh.push({ id: `${run.id}-${run.status}`, title: t.app.noteFinished, body: `${run.name} · ${run.status}` });
          }
        }
        if (fresh.length) setNotes((current) => [...fresh, ...current].slice(0, 12));
      } catch {
        setHealth(null);
        if (healthWasOk.current) {
          healthWasOk.current = false;
          setNotes((current) => [{ id: `down-${Date.now()}`, title: t.app.noteDown, body: t.app.degraded }, ...current].slice(0, 12));
        }
      }
    };
    void tick();
    const id = window.setInterval(() => void tick(), 10000);
    return () => window.clearInterval(id);
  }, [t]);

  const link = (item: NavItem) => (
    <NavLink
      key={item.to}
      to={item.to}
      end={item.end ?? false}
      title={t.app[item.key]}
      className={({ isActive }) =>
        `flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold ${collapsed ? "md:justify-center md:px-2" : ""} ${isActive ? "bg-accent text-white" : "text-muted hover:bg-ice hover:text-ink"}`
      }
    >
      <item.icon className="h-4 w-4 shrink-0" />
      <span className={collapsed ? "md:sr-only" : ""}>{t.app[item.key]}</span>
    </NavLink>
  );
  const advancedActive = advancedItems.some((item) => location.pathname.startsWith(item.to));
  const agentId = location.pathname.startsWith("/app/agents/") ? location.pathname.split("/")[3] : "";
  const crumbs = breadcrumb(location.pathname, t.app);
  const nav = (
    <nav className="flex flex-col gap-1">
      {items.map(link)}
      <details className="group mt-3" open={advancedActive || undefined}>
        <summary className={`flex cursor-pointer list-none items-center justify-between rounded-xl px-3 py-2 text-xs font-bold uppercase tracking-wide text-muted hover:text-ink ${collapsed ? "md:justify-center md:px-2" : ""}`} title={t.app.advanced}>
          <span className={collapsed ? "md:sr-only" : ""}>{t.app.advanced}</span>
          <ChevronDown className="h-4 w-4 transition group-open:rotate-180" />
        </summary>
        <div className="mt-1 flex flex-col gap-1">{advancedItems.map(link)}</div>
      </details>
    </nav>
  );

  return (
    <div className={`min-h-screen md:grid ${collapsed ? "md:grid-cols-[76px_1fr]" : "md:grid-cols-[240px_1fr]"}`}>
      <ApiKeyGate />
      <aside className="hidden border-r border-line bg-white/90 p-4 md:flex md:flex-col">
        <a href="/" title="Zentral Agent">
          <Logo compact={collapsed} />
        </a>
        <div className="mt-6 flex-1">{nav}</div>
        <button
          type="button"
          className="mt-4 inline-flex items-center justify-center gap-2 rounded-xl border border-line px-2 py-2 text-sm font-semibold text-muted hover:text-ink"
          aria-pressed={collapsed}
          aria-label={collapsed ? t.app.expand : t.app.collapse}
          onClick={() => setCollapsed((value) => !value)}
        >
          {collapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
          <span className={collapsed ? "sr-only" : ""}>{collapsed ? t.app.expand : t.app.collapse}</span>
        </button>
      </aside>
      <div>
        <header className="flex items-center justify-between gap-3 border-b border-line bg-white/90 px-4 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <button className="rounded-xl border border-line p-2 md:hidden" aria-label={open ? t.nav.close : t.nav.menu} onClick={() => setOpen((value) => !value)}>
              {open ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
            <nav aria-label="breadcrumb" className="truncate text-sm text-muted">
              {crumbs.map((crumb, index) => (
                <span key={crumb.to}>
                  {index > 0 ? <span className="px-1">/</span> : null}
                  {index === crumbs.length - 1 ? <span className="font-semibold text-ink">{crumb.label}</span> : <Link className="hover:text-accent" to={crumb.to}>{crumb.label}</Link>}
                </span>
              ))}
            </nav>
          </div>
          <div className="flex shrink-0 items-center gap-2 text-xs font-bold">
            <label className="sr-only" htmlFor="agent-switch">{t.app.agentSelect}</label>
            <select
              id="agent-switch"
              aria-label={t.app.agentSelect}
              className="hidden max-w-[180px] rounded-full border border-line bg-white px-2 py-1 text-ink lg:block"
              value={agents.some((agent) => agent.id === agentId) ? agentId : ""}
              onChange={(event) => navigate(event.target.value ? `/app/agents/${event.target.value}` : "/app/agents")}
            >
              <option value="">{t.app.allAgents}</option>
              {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
            </select>
            <div className="relative">
              <button
                type="button"
                className="relative rounded-full border border-line p-2 text-ink"
                aria-label={t.app.notifications}
                aria-expanded={notesOpen}
                onClick={() => setNotesOpen((value) => !value)}
              >
                <Bell className="h-4 w-4" />
                {notes.length ? <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-accent px-1 text-[10px] text-white">{notes.length}</span> : null}
              </button>
              {notesOpen ? (
                <div className="absolute right-0 z-20 mt-2 w-72 max-w-[calc(100vw-2rem)] rounded-2xl border border-line bg-white p-3 text-left shadow-lg">
                  <div className="mb-2 flex items-center justify-between">
                    <p className="font-semibold text-ink">{t.app.notifications}</p>
                    <button type="button" className="text-muted" onClick={() => setNotes([])}>{t.app.clearNotes}</button>
                  </div>
                  {notes.length === 0 ? <p className="text-sm font-medium text-muted">{t.app.noNotifications}</p> : (
                    <ul className="space-y-2">
                      {notes.map((note) => (
                        <li key={note.id} className="rounded-xl bg-ice px-2 py-1.5">
                          <p className="text-ink">{note.title}</p>
                          <p className="font-medium text-muted">{note.body}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ) : null}
            </div>
            <span className="hidden rounded-full bg-accent/10 px-2 py-1 text-accent lg:inline">{t.app.local}</span>
            <span className={health?.status === "ok" ? "text-emerald-700" : "text-warn"}>{health?.status === "ok" ? t.app.connected : t.app.degraded}</span>
            <button className="rounded-full border border-line px-2 py-1 uppercase" onClick={() => setLang(lang === "es" ? "en" : "es")}>
              {lang}
            </button>
          </div>
        </header>
        {open ? <div className="border-b border-line bg-white p-4 md:hidden">{nav}</div> : null}
        <main className="mx-auto max-w-6xl px-4 py-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function breadcrumb(pathname: string, labels: Record<NavKey | "newAgent", string>) {
  const parts = pathname.split("/").filter(Boolean);
  const trail = [{ to: "/app", label: labels.overview }];
  const section = parts[1];
  const key = section ? sectionLabel[section] : undefined;
  if (key) trail.push({ to: `/app/${section}`, label: labels[key] });
  if (parts[2]) {
    trail.push({ to: pathname, label: parts[2] === "new" ? labels.newAgent : parts[2].slice(0, 8) });
  }
  return trail;
}
