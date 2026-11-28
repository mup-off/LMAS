import { Loader2 } from "lucide-react";
import { useEffect, useRef } from "react";

export const RISK_STYLES = {
  High: { text: "text-high", bg: "bg-high-soft", dot: "bg-high", hex: "var(--color-high)" },
  Medium: { text: "text-medium", bg: "bg-medium-soft", dot: "bg-medium", hex: "var(--color-medium)" },
  Low: { text: "text-low", bg: "bg-low-soft", dot: "bg-low", hex: "var(--color-low)" },
};

export function cx(...parts) {
  return parts.filter(Boolean).join(" ");
}

export function fmt(n, digits = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return Number(n).toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function PageHeader({ code, title, subtitle, actions }) {
  return (
    <header className="rise mb-7 flex flex-wrap items-end justify-between gap-4">
      <div>
        {code && (
          <div className="mb-2 inline-flex items-center gap-2 rounded-full bg-accent-soft px-3 py-1 text-xs font-semibold text-accent">
            <span className="size-1.5 rounded-full bg-accent" />
            {code}
          </div>
        )}
        <h1 className="font-display text-3xl leading-tight font-bold tracking-tight md:text-[2.6rem]">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-[15px] text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Panel({ title, code, children, className, actions, style }) {
  return (
    <section className={cx("rise min-w-0 rounded-3xl bg-panel shadow-card ring-1 ring-line/60", className)} style={style}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5">
          <h2 className="flex items-center gap-2 font-display text-lg font-semibold tracking-tight">
            {code && (
              <span className="rounded-md bg-chrome px-1.5 py-0.5 font-mono text-[10px] font-medium text-chrome-ink">
                {code}
              </span>
            )}
            {title}
          </h2>
          {actions}
        </div>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

const STAT_TONES = {
  high: { icon: "bg-high-soft text-high", bar: "bg-high" },
  medium: { icon: "bg-medium-soft text-medium", bar: "bg-medium" },
  accent: { icon: "bg-accent-soft text-accent", bar: "bg-accent" },
  default: { icon: "bg-chrome text-chrome-ink", bar: "bg-chrome" },
};

/** KPI tile. `meter` (0–1) draws a thin progress bar, e.g. share of products affected. */
export function Stat({ label, value, note, tone = "default", icon: Icon, meter, delay = 0 }) {
  const t = STAT_TONES[tone] || STAT_TONES.default;
  return (
    <div className="rise group rounded-3xl bg-panel p-4 shadow-card ring-1 ring-line/60 transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lift"
         style={{ animationDelay: `${delay}ms` }}>
      <div className="flex items-start justify-between gap-2">
        <div className="text-[13px] font-medium text-muted">{label}</div>
        {Icon && (
          <div className={cx("grid size-8 shrink-0 place-items-center rounded-xl transition-transform group-hover:rotate-[-6deg]", t.icon)}>
            <Icon className="size-4" />
          </div>
        )}
      </div>
      <div className="mt-1 font-display text-[2.1rem] leading-none font-bold tracking-tight tabular">{value}</div>
      {note && <div className="mt-1.5 text-xs text-muted">{note}</div>}
      {meter !== undefined && (
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-line/70">
          <div className={cx("h-full rounded-full transition-all duration-700", t.bar)}
               style={{ width: `${Math.min(1, Math.max(0, meter)) * 100}%` }} />
        </div>
      )}
    </div>
  );
}

export function RiskBadge({ risk }) {
  if (!risk) return <span className="text-muted">—</span>;
  const s = RISK_STYLES[risk];
  return (
    <span className={cx("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold", s.bg, s.text)}>
      <span className={cx("size-1.5 rounded-full", s.dot, risk === "High" && "animate-pulse")} />
      {risk}
    </span>
  );
}

export function Button({ children, variant = "primary", className, ...props }) {
  const styles = {
    primary: "bg-strong text-strong-ink hover:bg-accent hover:text-accent-ink shadow-card",
    accent: "bg-accent text-accent-ink hover:bg-strong hover:text-strong-ink shadow-[0_8px_20px_-8px_var(--color-accent)]",
    ghost: "bg-panel text-ink ring-1 ring-line hover:ring-ink/30",
  }[variant];
  return (
    <button
      className={cx(
        "inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm font-semibold transition-all duration-200 active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50",
        styles, className,
      )}
      {...props}
    >
      {children}
    </button>
  );
}

export function Field({ label, children, hint }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[13px] font-semibold text-ink/80">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-muted">{hint}</span>}
    </label>
  );
}

export const inputClass =
  "w-full rounded-xl border border-line bg-field px-3.5 py-2.5 text-sm text-ink outline-none transition-all focus:border-accent focus:bg-panel focus:ring-4 focus:ring-accent/15";

/** Segmented pill control: options = [[value, label], ...] */
export function Segmented({ options, value, onChange }) {
  return (
    <div className="inline-flex rounded-full bg-line/60 p-1">
      {options.map(([v, label]) => (
        <button key={v} type="button" onClick={() => onChange(v)}
                className={cx("rounded-full px-3.5 py-1.5 text-sm font-semibold transition-all",
                              value === v ? "bg-panel text-ink shadow-card" : "text-muted hover:text-ink")}>
          {label}
        </button>
      ))}
    </div>
  );
}

export function Loading({ label = "Loading" }) {
  return (
    <div className="flex items-center gap-2 py-10 text-sm text-muted">
      <Loader2 className="size-4 animate-spin text-accent" /> {label}…
    </div>
  );
}

export function ErrorNote({ error }) {
  if (!error) return null;
  return (
    <div className="mb-4 rounded-2xl bg-high-soft px-4 py-3 text-sm font-medium text-high ring-1 ring-high/20">
      {error.message || String(error)}
    </div>
  );
}

export function Empty({ children }) {
  return <div className="py-10 text-center text-sm text-muted">{children}</div>;
}

export function Table({ columns, rows, rowKey = "id", onRowClick, empty = "No data." }) {
  if (!rows?.length) return <Empty>{empty}</Empty>;
  return (
    <div className="-mx-5 overflow-x-auto px-5">
      <table className="w-full min-w-max border-separate border-spacing-0 text-sm">
        <thead>
          <tr>
            {columns.map((c, i) => (
              <th key={c.key}
                  className={cx("bg-field px-3 py-2.5 text-left text-xs font-semibold text-muted",
                                i === 0 && "rounded-l-xl", i === columns.length - 1 && "rounded-r-xl",
                                c.align === "right" && "text-right")}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row[rowKey]}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={cx("group transition-colors", onRowClick && "cursor-pointer")}>
              {columns.map((c, i) => (
                <td key={c.key}
                    className={cx("border-b border-line/70 px-3 py-2.5 transition-colors",
                                  onRowClick && "group-hover:bg-accent-soft/40",
                                  i === 0 && onRowClick && "relative before:absolute before:inset-y-1.5 before:left-0 before:w-1 before:rounded-full before:bg-accent before:opacity-0 before:transition-opacity group-hover:before:opacity-100",
                                  c.align === "right" && "text-right font-mono text-[13px] tabular", c.className)}>
                  {c.render ? c.render(row) : row[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const PILL_TONES = {
  muted: "bg-field text-muted ring-1 ring-line", accent: "bg-accent-soft text-accent", medium: "bg-medium-soft text-medium",
  low: "bg-low-soft text-low", high: "bg-high-soft text-high", dark: "bg-chrome text-chrome-ink",
};

/** Small rounded status label. */
export function Pill({ tone = "muted", children, className }) {
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap",
                        PILL_TONES[tone], className)}>
      {children}
    </span>
  );
}

export const PRIORITY_TONE = { HIGH: "high", NORMAL: "muted", LOW: "muted" };

/**
 * Wrapper for a create/edit form shown next to a list. On normal screens it appears above the list
 * and scrolls into view when opened; on very wide screens (2xl) it sits beside the list.
 */
export function SidePanel({ children }) {
  const ref = useRef(null);
  useEffect(() => {
    ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);
  return <div ref={ref} className="order-first min-w-0 scroll-mt-4 2xl:order-none">{children}</div>;
}
