import { Activity, Bot, FlaskConical, GitCompare, Layers3, Menu, Radar, Settings, ShieldCheck, SquareActivity, Waypoints, X, Zap } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api, type Health } from "../api/client";
import { Logo } from "../components/Logo";
import { useI18n } from "../i18n/I18n";

const items = [
  { to: "/app", icon: SquareActivity, key: "overview", end: true },
  { to: "/app/agents", icon: Bot, key: "agents" },
  { to: "/app/scenarios", icon: Layers3, key: "scenarios" },
  { to: "/app/stress", icon: Zap, key: "stress" },
  { to: "/app/chaos", icon: Activity, key: "chaos" },
  { to: "/app/runs", icon: Waypoints, key: "runs" },
  { to: "/app/blackbox", icon: Radar, key: "blackbox" },
  { to: "/app/gate", icon: ShieldCheck, key: "gate" },
  { to: "/app/compare", icon: GitCompare, key: "compare" },
  { to: "/app/demo", icon: FlaskConical, key: "demo" },
  { to: "/app/settings", icon: Settings, key: "settings" },
] as const;

export function Shell() {
  const { t, lang, setLang } = useI18n();
  const [open, setOpen] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    const tick = () => api<Health>("/api/v1/health").then(setHealth).catch(() => setHealth(null));
    tick();
    const id = window.setInterval(tick, 10000);
    return () => window.clearInterval(id);
  }, []);
  const nav = (
    <nav className="flex flex-col gap-1">
      {items.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={"end" in item ? item.end : false}
          className={({ isActive }) =>
            `flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold ${isActive ? "bg-accent text-white" : "text-muted hover:bg-ice hover:text-ink"}`
          }
        >
          <item.icon className="h-4 w-4" />
          {t.app[item.key]}
        </NavLink>
      ))}
    </nav>
  );
  return (
    <div className="min-h-screen md:grid md:grid-cols-[240px_1fr]">
      <aside className="hidden border-r border-line bg-white/90 p-4 md:block">
        <a href="/">
          <Logo />
        </a>
        <div className="mt-6">{nav}</div>
      </aside>
      <div>
        <header className="flex items-center justify-between border-b border-line bg-white/90 px-4 py-3">
          <div className="flex items-center gap-3">
            <button className="rounded-xl border border-line p-2 md:hidden" aria-label={open ? t.nav.close : t.nav.menu} onClick={() => setOpen((value) => !value)}>
              {open ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
            <p className="text-sm text-muted">{location.pathname}</p>
          </div>
          <div className="flex items-center gap-2 text-xs font-bold">
            <span className="rounded-full bg-accent/10 px-2 py-1 text-accent">{t.app.local}</span>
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
