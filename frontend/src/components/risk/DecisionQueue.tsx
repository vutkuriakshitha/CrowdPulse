"use client";

import clsx from "clsx";
import { useState } from "react";
import { ackAction, TwinAction, TwinAlert } from "@/services/api";
import { BAND_META, Empty, Notice, RiskBadge, toBand } from "@/components/console/ui";

function topLabels(a: TwinAlert): string[] {
  const e = a.explanation;
  if (!e || typeof e === "string") return [];
  if (e.top_labels?.length) return e.top_labels;
  return (e.contributions || []).slice(0, 3).map((c) => c.label || c.feature);
}

function statusOf(act: TwinAction): string {
  return (act.status || "pending").toLowerCase();
}

const URGENCY: Record<string, { label: string; cls: string }> = {
  immediate: { label: "Act now", cls: "border-signal-red/40 bg-tint-red text-signal-red" },
  act_soon: { label: "Act within 5 min", cls: "border-signal-orange/40 bg-tint-orange text-signal-orange" },
  prepare: { label: "Prepare", cls: "border-signal-yellow/40 bg-tint-yellow text-signal-yellow" },
};

function deadline(min?: number): string | null {
  if (min == null) return null;
  return min <= 0 ? "Do now" : `Do within ${min} min`;
}

function pendingDeadline(act: TwinAction): string | null {
  if ((act.status || "pending").toLowerCase() !== "pending") return null;
  return deadline(act.payload?.act_within_min);
}

function timeOf(ts?: number): string {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

type Props = {
  alerts: TwinAlert[];
  onAcked?: (alert: TwinAlert) => void;
  limit?: number;
  compact?: boolean;
};

/**
 * Operator decision queue: each alert lists ranked recommended actions.
 * Accept / Dismiss is sent to the backend and recorded with the operator's name and time.
 */
export function DecisionQueue({ alerts, onAcked, limit = 6, compact = false }: Props) {
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [local, setLocal] = useState<Record<string, TwinAlert>>({});

  const visible = alerts.map((a) => local[a.id] || a);
  const pendingCount = visible.reduce((n, a) => n + (a.actions || []).filter((x) => statusOf(x) === "pending").length, 0);

  const onAck = async (alert: TwinAlert, act: TwinAction, status: "accepted" | "dismissed") => {
    const key = `${alert.id}:${act.action_type}`;
    setBusyKey(key);
    setError(null);
    try {
      const res = await ackAction({ alert_id: alert.id, action_type: act.action_type, status });
      setLocal((prev) => ({ ...prev, [alert.id]: res.alert }));
      onAcked?.(res.alert);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not record the decision");
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <section className="panel flex flex-col">
      <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
        <div>
          <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />Decision queue</h2>
          <p className="mt-0.5 text-xs text-mist">Actions for zones at High risk or heading to crush-risk density, with what to do and by when. Every choice is logged.</p>
        </div>
        <span className={clsx("chip", pendingCount > 0 && "!border-signal-orange/40 !bg-tint-orange !text-signal-orange")}>
          {pendingCount} pending
        </span>
      </div>

      <div className={clsx("space-y-3 overflow-auto p-4", !compact && "max-h-[calc(100vh-12rem)]")}>
        {error && <Notice tone="error">{error}</Notice>}

        {visible.slice(0, limit).map((a) => {
          const band = toBand(a.band);
          const m = BAND_META[band];
          const labels = topLabels(a);
          const actions = (a.actions || []).slice(0, compact ? 3 : 6);
          return (
            <article key={a.id} className={clsx("overflow-hidden rounded-xl border bg-panel", m.border)}>
              <header className={clsx("flex flex-wrap items-center justify-between gap-2 px-4 py-3", m.tint)}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-semibold text-ink">Zone {a.zone_code}</span>
                  {a.urgency && URGENCY[a.urgency] && (
                    <span className={clsx("chip !py-0.5 text-xs font-semibold", URGENCY[a.urgency].cls)}>
                      {URGENCY[a.urgency].label}
                    </span>
                  )}
                </div>
                <RiskBadge band={band} score={a.dcrs} />
              </header>

              <div className="space-y-3 px-4 py-3">
                {a.headline && <p className="text-sm font-medium text-ink">{a.headline}</p>}
                {labels.length > 0 && (
                  <div>
                    <div className="mb-1 text-xs text-mist">Main reasons</div>
                    <div className="flex flex-wrap gap-1.5">
                      {labels.map((lab) => (
                        <span key={lab} className="rounded-full border border-line bg-soft px-2 py-0.5 text-xs text-ink">
                          {lab}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {!compact && a.rationale && <p className="text-sm text-mist">{a.rationale}</p>}

                <ol className="space-y-2">
                  {actions.map((act, idx) => {
                    const conf = typeof act.confidence === "number" ? act.confidence : null;
                    const st = statusOf(act);
                    const pending = st === "pending";
                    const busy = busyKey === `${a.id}:${act.action_type}`;
                    return (
                      <li key={act.action_type + act.title} className="rounded-lg border border-line bg-soft/40 px-3 py-2.5">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0 text-sm text-ink">
                            <span className="mr-1.5 font-mono text-xs text-mist">{idx + 1}.</span>
                            {act.title}
                          </div>
                          {conf != null && (
                            <span
                              className="shrink-0 text-xs text-mist"
                              title="Trigger strength: how far the live readings are past this action's threshold. 50% = just at the threshold."
                            >
                              <b className="font-mono text-ink">{Math.round(conf * 100)}%</b> match
                            </span>
                          )}
                        </div>
                        {typeof act.payload?.trigger === "string" && act.payload.trigger && (
                          <p className="mt-1 text-xs text-mist">Triggered by: {act.payload.trigger}</p>
                        )}
                        {pendingDeadline(act) && (
                          <p className="mt-1 text-xs font-semibold text-signal-orange">{pendingDeadline(act)}</p>
                        )}
                        {!compact && Array.isArray(act.payload?.steps) && act.payload.steps.length > 0 && (
                          <ol className="mt-1.5 list-decimal space-y-0.5 pl-5 text-xs text-ink">
                            {act.payload.steps.map((s) => (
                              <li key={s}>{s}</li>
                            ))}
                          </ol>
                        )}
                        {!compact && act.payload?.announcements && (
                          <details className="mt-1.5 text-xs">
                            <summary className="cursor-pointer text-accent">Announcement text ({Object.keys(act.payload.announcements).length} languages)</summary>
                            <dl className="mt-1 space-y-1">
                              {Object.entries(act.payload.announcements).map(([lang, msg]) => (
                                <div key={lang}>
                                  <dt className="font-semibold text-mist">{lang}</dt>
                                  <dd className="text-ink">{msg}</dd>
                                </div>
                              ))}
                            </dl>
                          </details>
                        )}
                        {conf != null && (
                          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line/60">
                            <div className="h-full rounded-full bg-accent" style={{ width: `${Math.round(conf * 100)}%` }} />
                          </div>
                        )}
                        <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
                          {pending ? (
                            <>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => onAck(a, act, "dismissed")}
                                className="btn-outline btn-sm"
                              >
                                Dismiss
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => onAck(a, act, "accepted")}
                                className="btn-primary btn-sm"
                              >
                                {busy ? <span className="spinner spinner-on-accent" aria-hidden /> : null}
                                Accept
                              </button>
                            </>
                          ) : (
                            <span
                              className={clsx(
                                "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold",
                                st === "accepted" ? "bg-tint-green text-signal-green" : "bg-soft text-mist",
                              )}
                            >
                              {st === "accepted" ? "✓ Accepted" : st === "dismissed" ? "Dismissed" : st}
                              {(act.acked_by_name || act.acked_by) && (
                                <span className="font-normal">
                                  by {act.acked_by_name || act.acked_by}
                                  {act.acked_at ? ` at ${timeOf(act.acked_at)}` : ""}
                                </span>
                              )}
                            </span>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ol>
              </div>
            </article>
          );
        })}

        {!visible.length && (
          <Empty title="Nothing needs a decision">
            Alerts appear here when a zone reaches High (60+) or Critical (80+).
          </Empty>
        )}
      </div>
    </section>
  );
}
