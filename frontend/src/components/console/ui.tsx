"use client";

import clsx from "clsx";
import { ReactNode } from "react";

/* ───────────────────────── Risk bands ─────────────────────────
   Every band has a colour, a word and a shape, so it can be read
   without relying on colour alone (colour-blind safe, print safe).
   "none" = zone has no data yet; it must never look like "green". */

export type Band = "green" | "yellow" | "orange" | "red" | "none";

export const BAND_META: Record<
  Band,
  { label: string; range: string; text: string; bg: string; tint: string; border: string; hex: string; textHex: string; tintHex: string }
> = {
  green: {
    label: "Normal",
    range: "0–39",
    text: "text-signal-green",
    bg: "bg-signal-green",
    tint: "bg-tint-green",
    border: "border-signal-green/40",
    hex: "#15803d",
    textHex: "#15803d",
    tintHex: "#dcfce7",
  },
  yellow: {
    label: "Elevated",
    range: "40–59",
    text: "text-signal-yellow",
    bg: "bg-signal-yellow",
    tint: "bg-tint-yellow",
    border: "border-signal-yellow/40",
    hex: "#ca8a04",
    textHex: "#8a5a00",
    tintHex: "#fef3c7",
  },
  orange: {
    label: "High",
    range: "60–79",
    text: "text-signal-orange",
    bg: "bg-signal-orange",
    tint: "bg-tint-orange",
    border: "border-signal-orange/40",
    hex: "#ea580c",
    textHex: "#c2410c",
    tintHex: "#ffedd5",
  },
  red: {
    label: "Critical",
    range: "80–100",
    text: "text-signal-red",
    bg: "bg-signal-red",
    tint: "bg-tint-red",
    border: "border-signal-red/40",
    hex: "#dc2626",
    textHex: "#b91c1c",
    tintHex: "#fee2e2",
  },
  none: {
    label: "No data",
    range: "not monitored",
    text: "text-signal-none",
    bg: "bg-signal-none",
    tint: "bg-tint-none",
    border: "border-line",
    hex: "#94a3b8",
    textHex: "#526072",
    tintHex: "#f1f5f9",
  },
};

export const BANDS: Band[] = ["green", "yellow", "orange", "red"];

/** Normalise whatever the API sends ("unmonitored", null, "RED") into a Band. */
export function toBand(raw: string | null | undefined): Band {
  const b = (raw || "").toLowerCase();
  if (b === "green" || b === "yellow" || b === "orange" || b === "red") return b;
  return "none";
}

export function bandOfScore(score: number | null | undefined): Band {
  if (score == null || !Number.isFinite(score)) return "none";
  if (score >= 80) return "red";
  if (score >= 60) return "orange";
  if (score >= 40) return "yellow";
  return "green";
}

// Kept for older imports.
export const BAND_TEXT: Record<string, string> = Object.fromEntries(Object.entries(BAND_META).map(([k, v]) => [k, v.text]));
export const BAND_BG: Record<string, string> = Object.fromEntries(Object.entries(BAND_META).map(([k, v]) => [k, v.bg]));
export const BAND_SOFT: Record<string, string> = Object.fromEntries(
  Object.entries(BAND_META).map(([k, v]) => [k, `${v.tint} ${v.text} ${v.border}`]),
);

/** Shape glyph per band: circle, triangle, diamond, square; dashed ring for no data. */
export function BandShape({ band, size = 10, className }: { band: Band; size?: number; className?: string }) {
  const c = "currentColor";
  return (
    <svg width={size} height={size} viewBox="0 0 10 10" aria-hidden className={clsx("shrink-0", className)}>
      {band === "green" && <circle cx="5" cy="5" r="4.2" fill={c} />}
      {band === "yellow" && <path d="M5 0.6 9.6 9.2H0.4Z" fill={c} />}
      {band === "orange" && <path d="M5 0.3 9.7 5 5 9.7 0.3 5Z" fill={c} />}
      {band === "red" && <rect x="0.8" y="0.8" width="8.4" height="8.4" rx="1" fill={c} />}
      {band === "none" && <circle cx="5" cy="5" r="3.8" fill="none" stroke={c} strokeWidth="1.4" strokeDasharray="2 1.6" />}
    </svg>
  );
}

/** The standard risk label: shape + word (+ optional score). Use this everywhere a band is shown. */
export function RiskBadge({
  band,
  score,
  size = "md",
  className,
}: {
  band: Band | string | null | undefined;
  score?: number | null;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const b = typeof band === "string" ? toBand(band) : band ?? "none";
  const m = BAND_META[b];
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border font-semibold",
        m.tint,
        m.text,
        m.border,
        size === "sm" && "px-2 py-0.5 text-[11px]",
        size === "md" && "px-2.5 py-0.5 text-xs",
        size === "lg" && "px-3 py-1 text-sm",
        className,
      )}
    >
      <BandShape band={b} size={size === "lg" ? 11 : 9} />
      {m.label}
      {score != null && b !== "none" && <span className="font-mono tabular-nums">{Math.round(score)}</span>}
    </span>
  );
}

// Older name, same look.
export function BandBadge({ band, children }: { band: string; children?: ReactNode }) {
  const score = typeof children === "string" || typeof children === "number" ? Number(children) : null;
  return <RiskBadge band={band} score={Number.isFinite(score) ? score : null} size="sm" />;
}

/** Legend for maps and charts: all four bands with words and ranges. */
export function RiskLegend({ counts, compact = false }: { counts?: Partial<Record<Band, number>>; compact?: boolean }) {
  const items: Band[] = [...BANDS, "none"];
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-2" aria-label="Risk band legend">
      {items.map((b) => {
        const m = BAND_META[b];
        if (b === "none" && counts && !counts.none) return null;
        return (
          <li key={b} className="flex items-center gap-1.5 text-xs text-mist">
            <span className={m.text}>
              <BandShape band={b} size={10} />
            </span>
            <span className="font-medium text-ink">{m.label}</span>
            {!compact && <span>{m.range}</span>}
            {counts && <span className="font-mono text-ink">· {counts[b] ?? 0}</span>}
          </li>
        );
      })}
    </ul>
  );
}

/* ───────────────────────── Layout helpers ───────────────────────── */

/** The page title lives in the top bar; this strip carries the description and page actions. */
export function PageHeader({
  description,
  actions,
}: {
  title?: string;
  description?: string;
  actions?: ReactNode;
}) {
  if (!description && !actions) return null;
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
      {description ? <p className="max-w-2xl text-sm text-mist">{description}</p> : <span />}
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Section({
  title,
  hint,
  action,
  children,
  className,
  flush,
}: {
  title: string;
  hint?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  flush?: boolean;
}) {
  return (
    <section className={clsx("panel", className)}>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line/80 px-5 py-4">
        <div className="min-w-0">
          <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />{title}</h2>
          {hint && <p className="mt-1 pl-[0.8rem] text-xs text-mist">{hint}</p>}
        </div>
        {action}
      </div>
      <div className={flush ? "" : "p-5"}>{children}</div>
    </section>
  );
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-10 text-center">
      <div className="relative mb-4 flex h-16 w-16 items-center justify-center">
        <span className="absolute inset-0 rounded-full bg-brand opacity-[0.12]" aria-hidden />
        <span className="absolute inset-2 rounded-full border border-dashed border-accent/30" aria-hidden />
        <span className="icon-tile relative h-9 w-9 !rounded-full bg-panel">
          <svg width="20" height="14" viewBox="0 0 48 34" fill="none" aria-hidden>
            <path className="pulse-line" d="M2 19H9l4-11 6 22 6-27 6 28 5-19 3 7h7" stroke="currentColor" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
      </div>
      <div className="font-display text-[15px] font-semibold text-ink">{title}</div>
      {children && <p className="mt-1 max-w-sm text-sm text-mist">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Kpi({
  label,
  value,
  sub,
  tone,
  icon,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: Band | "accent";
  icon?: ReactNode;
}) {
  const valueTone = tone === "accent" ? "text-gradient" : tone ? BAND_META[tone].text : "text-ink";
  const bar = tone && tone !== "accent" && tone !== "none" ? BAND_META[tone].bg : "bg-spark";
  return (
    <div className="panel panel-hover overflow-hidden px-5 pb-5 pt-6">
      <span className={clsx("absolute inset-x-0 top-0 h-1", bar)} aria-hidden />
      <span
        className="pointer-events-none absolute -right-10 -top-12 h-36 w-36 rounded-full bg-brand opacity-[0.07] blur-xl"
        aria-hidden
      />
      <div className="relative flex items-center justify-between gap-2">
        <div className="text-[11px] font-bold uppercase tracking-[0.08em] text-mist">{label}</div>
        {icon && <div className="icon-tile h-10 w-10">{icon}</div>}
      </div>
      <div className={clsx("relative mt-3 font-display text-[40px] font-bold leading-none tracking-tight tabular-nums", valueTone)}>
        {value}
      </div>
      {sub && <div className="relative mt-3 text-xs text-mist">{sub}</div>}
    </div>
  );
}

export function Notice({
  tone = "info",
  children,
}: {
  tone?: "info" | "success" | "warning" | "error";
  children: ReactNode;
}) {
  const cls = {
    info: "border-accent/30 bg-accent-soft text-ink",
    success: "border-signal-green/30 bg-tint-green text-signal-green",
    warning: "border-signal-orange/30 bg-tint-orange text-signal-orange",
    error: "border-signal-red/30 bg-tint-red text-signal-red",
  }[tone];
  return (
    <div role={tone === "error" ? "alert" : "status"} className={clsx("rounded-2xl border px-4 py-3 text-sm", cls)}>
      {children}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("skeleton", className)} aria-hidden />;
}
