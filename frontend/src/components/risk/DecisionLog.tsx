"use client";

import { useCallback, useEffect, useState } from "react";
import { DecisionLogEntry, fetchDecisionLog } from "@/services/api";
import { Empty, RiskBadge, Skeleton } from "@/components/console/ui";

function when(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

const DECISION_STYLE: Record<string, string> = {
  accepted: "border-signal-green/40 bg-tint-green text-signal-green",
  dismissed: "border-line bg-soft text-mist",
  executed: "border-accent/40 bg-accent-soft text-accent",
};

/** Audit trail of every operator decision, read from the database (GET /decisions/log). */
export function DecisionLog({ refreshKey = 0 }: { refreshKey?: number }) {
  const [rows, setRows] = useState<DecisionLogEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    fetchDecisionLog(30)
      .then((d) => {
        setRows(d.entries || []);
        setError(null);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Decision log unavailable"));
  }, []);

  useEffect(() => {
    load();
    const id = window.setInterval(load, 15000);
    return () => window.clearInterval(id);
  }, [load, refreshKey]);

  return (
    <section className="panel">
      <div className="border-b border-line px-5 py-3.5">
        <h2 className="font-display text-[16px] font-semibold text-ink"><span className="title-tick" aria-hidden />Decision log</h2>
        <p className="mt-0.5 text-xs text-mist">Every accepted or dismissed action, who decided, and what triggered it. Saved permanently.</p>
      </div>
      {rows === null && !error ? (
        <div className="space-y-2 p-5">
          <Skeleton className="h-8 w-full" />
          <Skeleton className="h-8 w-full" />
        </div>
      ) : error ? (
        <Empty title="Decision log unavailable">{error}</Empty>
      ) : rows && rows.length ? (
        <div className="overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>When</th>
                <th>Zone</th>
                <th>Risk at the time</th>
                <th>Action</th>
                <th>Decision</th>
                <th>Operator</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="whitespace-nowrap text-mist">{when(r.created_at)}</td>
                  <td className="font-semibold text-ink">{r.zone_code ?? "—"}</td>
                  <td>
                    <RiskBadge band={r.alert_band} score={r.alert_dcrs} size="sm" />
                  </td>
                  <td className="max-w-[320px] text-sm text-ink">
                    {r.action_title || r.action_type || "—"}
                    {r.trigger && <div className="text-xs text-mist">Triggered by: {r.trigger}</div>}
                  </td>
                  <td>
                    <span className={`chip capitalize ${DECISION_STYLE[r.decision || ""] || ""}`}>{r.decision || "—"}</span>
                  </td>
                  <td className="text-sm text-ink">{r.operator_name || r.operator || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty title="No decisions yet">Accept or dismiss an action in the decision queue and it will be recorded here.</Empty>
      )}
    </section>
  );
}
