import { Info, LoaderCircle } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Button({
  variant = "primary",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" }) {
  const styles = {
    primary: "bg-accent text-white shadow-cta hover:bg-accent-2",
    ghost: "bg-white text-accent border border-accent/25 hover:bg-ice",
    danger: "bg-danger text-white hover:opacity-90",
  }[variant];
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-full px-4 py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-50 ${styles} ${className}`}
      {...props}
    />
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-card border border-line bg-white p-5 shadow-card ${className}`}>{children}</section>;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-semibold text-ink">{label}</span>
      {hint ? <span className="mb-1.5 block text-xs font-normal leading-snug text-muted">{hint}</span> : null}
      {children}
    </label>
  );
}

export const controlClass =
  "w-full rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink outline-none focus:border-accent";

export function Badge({ status }: { status: string }) {
  const tone =
    status === "completed" || status === "PASS" || status === "ok" || status === "pass"
      ? "bg-ok/15 text-emerald-800"
      : status === "failed" || status === "FAIL" || status === "fail" || status === "error"
        ? "bg-danger/15 text-rose-700"
        : status === "INCONCLUSIVE" || status === "cancelled" || status === "cancelling" || status === "not_evaluated"
          ? "bg-amber-100 text-warn"
          : "bg-accent/10 text-accent";
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-bold uppercase tracking-wide ${tone}`}>{status}</span>;
}

export function Empty({ title, action }: { title: string; action?: ReactNode }) {
  return (
    <Card className="text-center">
      <p className="text-muted">{title}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </Card>
  );
}

export function Loading({ label }: { label: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-muted" role="status">
      <LoaderCircle className="h-4 w-4 animate-spin" />
      {label}
    </div>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return <p className="rounded-xl border border-danger/30 bg-danger/10 px-3 py-2 text-sm text-rose-800">{message}</p>;
}

export function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-2xl border border-line bg-ice px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">{label}</p>
      <p className="mt-1 font-display text-2xl font-semibold text-ink">{value}</p>
      {hint ? <p className="mt-1 text-xs leading-snug text-muted">{hint}</p> : null}
    </div>
  );
}

export function PageIntro({ label, body, points, how }: { label: string; body: string; points?: readonly string[]; how?: string }) {
  return (
    <section className="rounded-2xl border border-accent/30 bg-accent/[0.06] px-5 py-4 shadow-card" aria-label={label}>
      <div className="flex gap-3">
        <Info className="mt-0.5 h-5 w-5 shrink-0 text-accent" aria-hidden="true" />
        <div className="min-w-0">
          <p className="text-xs font-bold uppercase tracking-wide text-accent">{label}</p>
          <p className="mt-1 text-base font-medium leading-relaxed text-ink">{body}</p>
          {points && points.length > 0 ? (
            <>
              {how ? <p className="mt-3 text-xs font-bold uppercase tracking-wide text-muted">{how}</p> : null}
              <ul className="mt-2 space-y-1.5 text-sm leading-relaxed text-ink">
                {points.map((point) => (
                  <li key={point} className="flex gap-2">
                    <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden="true" />
                    <span>{point}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </div>
      </div>
    </section>
  );
}
